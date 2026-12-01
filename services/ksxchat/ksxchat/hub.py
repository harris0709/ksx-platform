"""도구 연결(Hub) — 대화 서버가 MCP 도구 17종을 부르는 두 방식. 도구 코드·범위 규칙은 같다(ksxmcp).

  StdioHub  운영 방식: 사용자 세션마다 MCP 서버 5개를 그 클레임(KSX_CLAIMS)으로 띄워 MCP(stdio)로 호출
  LocalHub  시험·평가 방식: 같은 프로세스에서 ksxmcp.registry를 직접 호출(MCP 전송만 빠짐 — 빠르다)

LLM에 주는 도구 이름은 "서버__도구"(OpenAI 함수 이름 규칙: 영문·숫자·_·-만).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack

SEP = "__"


def fn_name(server: str, tool: str) -> str:
    return f"{server.replace('-', '_')}{SEP}{tool}"


def split_fn(name: str) -> tuple[str, str]:
    srv, _, tool = name.partition(SEP)
    return srv.replace("_", "-"), tool


def openai_tools(schemas: dict[str, dict[str, dict]]) -> list[dict]:
    """MCP 스키마 → OpenAI tools 목록."""
    out = []
    for srv, ts in schemas.items():
        for t in ts.values():
            out.append({"type": "function", "function": {"name": fn_name(srv, t["name"]), "description": t["description"],
                                                          "parameters": t["inputSchema"]}})
    return out


class LocalHub:
    """같은 프로세스 호출(시험·평가) — 클레임 → ksxmcp Context."""

    def __init__(self, plan: str, repo: str, claims: dict):
        from ksxmcp import core, registry
        self.registry = registry
        self.ctx = core.load(plan, repo, claims)
        self.schemas = registry.schemas(repo)

    async def call(self, server: str, tool: str, args: dict) -> dict:
        return await asyncio.to_thread(self.registry.call, self.ctx, f"{server}.{tool}", args)

    async def close(self):
        return None


class StdioHub:
    """운영 방식 — MCP 서버 5개를 이 세션의 클레임으로 띄워 붙는다(서버 기동 약 1~2초, 세션 동안 유지)."""

    def __init__(self, plan: str, repo: str, claims: dict, servers: list[str] | None = None):
        self.plan, self.repo, self.claims = plan, repo, claims
        self.servers = servers or ["ksx-ontology", "ksx-ledger", "ksx-kpi", "ksx-timeseries", "ksx-docs"]
        self.sessions: dict = {}
        self.schemas: dict[str, dict[str, dict]] = {}
        self._stack = AsyncExitStack()

    async def start(self) -> "StdioHub":
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
        import ksxkg
        import ksxmcp
        paths = [os.path.dirname(os.path.dirname(os.path.abspath(m.__file__))) for m in (ksxmcp, ksxkg)]
        env = dict(os.environ, KSX_CLAIMS=json.dumps(self.claims, ensure_ascii=False),
                   PYTHONPATH=os.pathsep.join(paths + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]))
        for s in self.servers:
            p = StdioServerParameters(command=sys.executable, args=["-m", "ksxmcp", "serve", s, "--plan", self.plan],
                                      env=env, cwd=self.repo)
            r, w = await self._stack.enter_async_context(stdio_client(p))
            sess = await self._stack.enter_async_context(ClientSession(r, w))
            await sess.initialize()
            tools = (await sess.list_tools()).tools
            self.sessions[s] = sess
            self.schemas[s] = {t.name: {"name": t.name, "description": t.description or "",
                                        "inputSchema": getattr(t, "inputSchema", None) or getattr(t, "input_schema", {})}
                               for t in tools}
        return self

    async def call(self, server: str, tool: str, args: dict) -> dict:
        res = await self.sessions[server].call_tool(tool, args)
        txt = "".join(getattr(c, "text", "") for c in res.content)
        try:
            return json.loads(txt)
        except ValueError:
            return {"error": {"code": "unavailable", "message": txt[:300]}}

    async def close(self):
        await self._stack.aclose()
