"""MCP 서버(stdio) — 서버 이름 하나로 그 서버의 도구만 낸다(ksx-ontology · ksx-ledger · ksx-kpi · ksx-timeseries · ksx-docs).

범위: 이 프로세스는 한 사용자 세션의 것이다. ④ 대화 서버(GraphRAG)가 Keycloak 토큰을 검증한 뒤 그 클레임을
KSX_CLAIMS(JSON)로 넘겨 서버를 띄운다 — 도구 인자에는 범위가 없다(구현안내서 12.2). 클레임이 없으면 기동하지 않는다(기본 거부).

  KSX_CLAIMS='{"enterpriseId":"IMPIX","siteId":"HQ","plants":["P1"]}' python -m ksxmcp serve ksx-ledger
"""
from __future__ import annotations

import asyncio
import json
import os

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import core, registry


INSTRUCTIONS = ("KS X 9101 제조 온톨로지 도구. 결과는 {rows, provenance, scope, truncated} — 답변에는 provenance를 근거로 인용한다. "
                "회사·사업장·공장 범위는 토큰 클레임으로 정해져 있으므로 인자로 넘기지 않는다.")


def build(server: str, plan: str, repo: str, claims: dict) -> Server:
    ctx = core.load(plan, repo, claims)
    sch = registry.schemas(repo)
    if server not in sch:
        raise SystemExit(f"서버 {server} 없음 — {', '.join(sch)}")
    tools = [types.Tool.model_validate({"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]})
             for t in sch[server].values()]

    async def run_tool(name: str, arguments: dict | None) -> list:
        out = await asyncio.to_thread(registry.call, ctx, f"{server}.{name}", arguments or {})
        return [types.TextContent(type="text", text=json.dumps(out, ensure_ascii=False, default=str))], "error" in out

    if hasattr(Server, "list_tools"):                       # mcp 1.x — 데코레이터 API
        app = Server(server)

        @app.list_tools()
        async def list_tools() -> list[types.Tool]:
            return tools

        @app.call_tool()
        async def call_tool(name: str, arguments: dict | None):
            content, _ = await run_tool(name, arguments)
            return content
    else:                                                   # mcp 2.x — 처리기 인자 API
        async def on_list_tools(_ctx, _params) -> types.ListToolsResult:
            return types.ListToolsResult(tools=tools)

        async def on_call_tool(_ctx, params) -> types.CallToolResult:
            content, err = await run_tool(params.name, params.arguments)
            return types.CallToolResult(content=content, is_error=err)

        app = Server(server, version="0.1", instructions=INSTRUCTIONS, on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    return app


def serve(server: str, plan: str, repo: str):
    raw = os.environ.get("KSX_CLAIMS", "")
    if not raw:
        raise SystemExit("KSX_CLAIMS(검증된 토큰 클레임 JSON)가 없음 — 기본 거부")
    app = build(server, plan, repo, json.loads(raw))

    async def main():
        async with stdio_server() as (r, w):
            await app.run(r, w, app.create_initialization_options())
    asyncio.run(main())
