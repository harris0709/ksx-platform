"""S9 ③ MCP 서버 stdio 기동 시험 — 서버 5개가 도구 목록을 내고, 도구 하나를 호출하며, 클레임 없이는 뜨지 않는다."""
import asyncio
import json
import os
import subprocess
import sys

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

EXPECT = {"ksx-ontology": 9, "ksx-ledger": 9, "ksx-kpi": 2, "ksx-timeseries": 4, "ksx-docs": 2}   # + equipment_faults·production_output(2026-12-03) + find_inferred_events(#69) + ground_question(#75, 해석 단계 전용) + trace_lot(#144) + order_progress(#148)
CLAIMS = json.dumps({"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P1"]})


async def one(server: str) -> int:
    env = dict(os.environ, KSX_CLAIMS=CLAIMS)
    p = StdioServerParameters(command=sys.executable, args=["-m", "ksxmcp", "serve", server], env=env, cwd=os.getcwd())
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as c:
            await c.initialize()
            names = [t.name for t in (await c.list_tools()).tools]
            assert len(names) == EXPECT[server], (server, names)
            if server == "ksx-ledger":
                res = await c.call_tool("sql_query", {"sql": 'select count(*) as n from ksx."Lot"'})
                d = json.loads(res.content[0].text)
                assert d["scope"]["plants"] == ["P1"] and d["rows"][0]["n"] > 0, d
                res = await c.call_tool("sql_query", {"sql": "select set_config('app.plant_ids', 'P1,P2', false)"})
                assert json.loads(res.content[0].text)["error"]["code"] == "scope_denied"
            print(f"  {server}: 도구 {len(names)} — {', '.join(names)}")
    return len(names)


async def main():
    n = 0
    for s in EXPECT:
        n += await one(s)
    r = subprocess.run([sys.executable, "-m", "ksxmcp", "serve", "ksx-ledger"], env={k: v for k, v in os.environ.items() if k != "KSX_CLAIMS"},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "기본 거부" in (r.stderr + r.stdout), r
    print(f"MCP 서버 5개 · 도구 {n}종 stdio 기동 OK · 클레임 없으면 기동 거부 OK")


asyncio.run(main())
