"""ksxkg 명령행 — S5 지식 그래프(A-Box) 구성(구현안내서 8장).

  python -m ksxkg materialize --plan mapping/impix/s5_plan.yaml   # 원장 → Morph-KGC → 사업장 Named Graph → Fuseki
                     [--skip-morph] [--full]                      # 이전 물질화 파일 재사용 / 그래프 단위 교체 강제
  python -m ksxkg check       --plan …                            # 완료 기준: 가상 = SQL, 물질화 = 기대치, 그래프 분리
  python -m ksxkg query       --plan … --endpoint ontop|fuseki "SPARQL"   # 질의 한 건(확인용)
  python -m ksxkg validate    --plan mapping/impix/s6_plan.yaml [--seed]  # S6 SHACL 검증 / 의도적 위반 시험
  python -m ksxkg infer       --plan mapping/impix/s7_plan.yaml [--eval]  # S7 규칙 추론(+정확도 평가) / 평가만
  python -m ksxkg sync        --plan mapping/impix/s8_plan.yaml [--eval]  # S8 속성 그래프(AGE)·벡터(Qdrant) 동기화+정합·검색 평가
  python -m ksxkg sync        --plan mapping/impix/s8_plan.yaml --graphs <그래프 IRI,…>  # 바뀐 이름 그래프만 속성 그래프에 반영(빠름)
  python -m ksxkg sync-check  --plan mapping/impix/s8_plan.yaml         # S8 기능 점검: 삭제·라벨 변경·반영 지연(E2E-07) — 바꾼 뒤 되돌림
  python -m ksxkg search      --plan … --collection documents "질문"      # 벡터 검색 한 건(확인용, 문서는 현행만)
  python -m ksxkg evalset     --plan mapping/impix/s9_plan.yaml [--write] # S9 평가 세트: 구조·정답 재산출·홀드아웃 봉인 검사 / 정답 갱신
--plan을 생략하면 환경변수 S5_PLAN(기본 mapping/impix/s5_plan.yaml)을 쓴다.
"""
from __future__ import annotations

import argparse
import os
import sys

from .base import DbError, SparqlError, load_config, sparql


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ksxkg")
    ap.add_argument("cmd", choices=["materialize", "check", "query", "validate", "infer", "sync", "sync-check", "search", "evalset"])
    ap.add_argument("text", nargs="?", help="query: SPARQL")
    ap.add_argument("--plan", default=os.environ.get("S5_PLAN", "mapping/impix/s5_plan.yaml"))
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--endpoint", choices=["ontop", "fuseki"], default="fuseki", help="query: 질의할 엔드포인트")
    ap.add_argument("--skip-morph", action="store_true", help="materialize: 이전 N-Quads(out/kg/ksx.nq)를 다시 적재만")
    ap.add_argument("--full", action="store_true", help="materialize: 차이 반영 대신 그래프 단위 교체(PUT)")
    ap.add_argument("--seed", action="store_true", help="validate: 의도적 위반을 시험 그래프에 넣어 전건 검출·추론 제외 확인")
    ap.add_argument("--eval", action="store_true", help="infer: 규칙을 다시 실행하지 않고 현재 추론 결과만 정답 사례와 비교 / sync: 검색 평가만")
    ap.add_argument("--skip-vectors", action="store_true", help="sync: 속성 그래프만(벡터 색인 생략)")
    ap.add_argument("--graphs", default="", help="sync: 바뀐 이름 그래프(IRI, 쉼표 구분)만 속성 그래프에 반영 — 반영 지연 E2E-07용, 벡터·평가 없음")
    ap.add_argument("--collection", default="noun_cards", choices=["noun_cards", "documents", "cases", "nodes"], help="search: 컬렉션")
    ap.add_argument("--write", action="store_true", help="evalset: 정답(answers.json)·분할(split.yaml)을 다시 쓴다")
    ap.add_argument("-k", type=int, default=5, help="search: 상위 k")
    a = ap.parse_args(argv)
    cfg = load_config(a.plan, a.repo)
    try:
        if a.cmd == "materialize":
            from .materialize import materialize
            return 0 if materialize(cfg, skip_morph=a.skip_morph, full=a.full) else 1
        if a.cmd == "check":
            from .check import check
            return 0 if check(cfg) else 1
        if a.cmd == "validate":
            from .validate import seed_test, validate
            return 0 if (seed_test(cfg) if a.seed else validate(cfg)) else 1
        if a.cmd == "infer":
            from .infer import infer
            return 0 if infer(cfg, eval_only=a.eval) else 1
        if a.cmd == "sync":
            if a.graphs:
                import time
                from .sync import code_labels, settings, sync_graphs
                t = time.time()
                kg, age = sync_graphs(cfg, settings(cfg), [g.strip() for g in a.graphs.split(",") if g.strip()], code_labels(cfg))
                print(f"S8 부분 반영 노드 {len(kg['nodes'])} · 관계 {len(kg['edges'])} → 노드 {age['nodes']} · 관계 {age['edges']} "
                      f"{time.time() - t:.2f}초")
                return 0
            from .sync import sync
            return 0 if sync(cfg, eval_only=a.eval, skip_vectors=a.skip_vectors) else 1
        if a.cmd == "sync-check":
            from .synccheck import sync_check
            return 0 if sync_check(cfg) else 1
        if a.cmd == "evalset":
            from .evalset import build
            return 0 if build(cfg, write=a.write) else 1
        if a.cmd == "search":
            from .sync import search_cli
            return search_cli(cfg, a.collection, a.text or sys.stdin.read(), a.k)
        if a.cmd == "query":
            ep = cfg.ontop if a.endpoint == "ontop" else cfg.query
            r = sparql(ep, a.text or sys.stdin.read())
            if r:
                cols = list(r[0])
                print("\t".join(cols))
                for x in r:
                    print("\t".join(x.get(c, "") for c in cols))
            print(f"({len(r)}행)")
            return 0
    except (DbError, SparqlError, RuntimeError) as e:
        print("오류:", e, file=sys.stderr)
        return 1
    return 0
