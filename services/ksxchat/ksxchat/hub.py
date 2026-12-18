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
            if (t.get("inputSchema") or {}).get("x-internal"):
                continue                                   # 해석 단계 전용 도구(ground_question)는 모델에 주지 않는다
            params, desc = llm_schema(t["inputSchema"], t["description"])
            out.append({"type": "function", "function": {"name": fn_name(srv, t["name"]), "description": desc,
                                                          "parameters": params}})
    return out


COMBINATORS = ("oneOf", "anyOf", "allOf")


def llm_schema(schema: dict, desc: str) -> tuple[dict, str]:
    """모델에 주는 인자 형식 — 맨 위 oneOf·anyOf·allOf는 빼고 그 조건을 설명 글로 옮긴다(결정 #84).
    Anthropic API는 맨 위 조합 규칙을 받지 않는다(2026-12-17 claude-opus-5.5: get_cleansing_history·alarm_history의
    anyOf로 모든 요청이 400). 조건 검사는 도구 입구(registry jsonschema)가 그대로 하므로 어기면 오류로 되돌아온다."""
    if not any(k in schema for k in COMBINATORS):
        return schema, desc
    params = {k: v for k, v in schema.items() if k not in COMBINATORS}
    notes = []
    for k in COMBINATORS:
        alts = [a.get("required") for a in schema.get(k) or [] if isinstance(a, dict) and a.get("required")]
        if alts:
            names = ["+".join(r) for r in alts]
            notes.append(("다음 인자 중 하나 이상 필요: " if k != "allOf" else "다음 인자 모두 필요: ") + "·".join(names))
    return params, desc + (" [인자 조건] " + "; ".join(notes) if notes else "")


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
    """운영 방식 — MCP 서버 5개를 이 세션의 클레임으로 띄워 붙는다(서버 기동 약 1~2초, 세션 동안 유지).

    MCP stdio 연결(anyio 작업 그룹)은 연 작업(task)에서 닫아야 한다. 요청을 처리하는 작업은 요청마다 다르므로,
    연결은 허브 전용 작업 하나가 열고 유지하다가 close() 신호를 받으면 같은 작업에서 닫는다.
    (요청 작업에서 열고 다른 요청 작업에서 닫으면 "Attempted to exit cancel scope in a different task" — 2026-12-03 PC)
    """

    def __init__(self, plan: str, repo: str, claims: dict, servers: list[str] | None = None):
        self.plan, self.repo, self.claims = plan, repo, claims
        self.servers = servers or ["ksx-ontology", "ksx-ledger", "ksx-kpi", "ksx-timeseries", "ksx-docs"]
        self.sessions: dict = {}
        self.schemas: dict[str, dict[str, dict]] = {}
        self._task: asyncio.Task | None = None
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._err: BaseException | None = None

    @property
    def alive(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> "StdioHub":
        self._task = asyncio.create_task(self._run(), name="ksx-mcp-hub")
        await self._ready.wait()
        if self._err is not None:
            raise self._err
        return self

    async def _run(self):
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
        import ksxkg
        import ksxmcp
        try:
            paths = [os.path.dirname(os.path.dirname(os.path.abspath(m.__file__))) for m in (ksxmcp, ksxkg)]
            env = dict(os.environ, KSX_CLAIMS=json.dumps(self.claims, ensure_ascii=False),
                       PYTHONPATH=os.pathsep.join(paths + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]))
            async with AsyncExitStack() as stack:
                for s in self.servers:
                    p = StdioServerParameters(command=sys.executable, args=["-m", "ksxmcp", "serve", s, "--plan", self.plan],
                                              env=env, cwd=self.repo)
                    r, w = await stack.enter_async_context(stdio_client(p))
                    sess = await stack.enter_async_context(ClientSession(r, w))
                    await sess.initialize()
                    tools = (await sess.list_tools()).tools
                    self.sessions[s] = sess
                    self.schemas[s] = {t.name: {"name": t.name, "description": t.description or "",
                                                "inputSchema": getattr(t, "inputSchema", None) or getattr(t, "input_schema", {})}
                                       for t in tools}
                self._ready.set()
                await self._stop.wait()
        except BaseException as e:  # noqa: BLE001 — 기동 실패는 start()로, 실행 중 끊김은 alive=False로 알린다
            self._err = e
        finally:
            self.sessions = {}
            self._ready.set()

    async def call(self, server: str, tool: str, args: dict) -> dict:
        if server not in self.sessions:
            return {"error": {"code": "unavailable", "message": f"도구 서버 {server} 연결 없음"}}
        res = await self.sessions[server].call_tool(tool, args)
        txt = "".join(getattr(c, "text", "") for c in res.content)
        try:
            return json.loads(txt)
        except ValueError:
            return {"error": {"code": "unavailable", "message": txt[:300]}}

    async def close(self):
        self._stop.set()
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
