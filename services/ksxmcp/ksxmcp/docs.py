"""ksx-docs — 문서(SOP·규정) 검색과 조항 본문 (구현안내서 표 30·11.2, S9 D-4).

  search_docs  의미 검색(Qdrant documents) — 현행 판만(폐기·초안 제외), 문서·판·절·근거 노드
  get_clause   문서 번호 + 절 번호 → 현행 판의 그 절 본문(청크를 차례로 이어 절 경계로 자름)

범위: 문서는 사업장 단위(payload site) — 허용 사업장 문서만. 없는 문서·조항은 not_found(본문을 지어내지 않는다).
"""
from __future__ import annotations

import re

from ksxkg.sync import Embedder, Qdrant, Reranker, default_filter, retrieve, settings

from .core import Context, ToolError, result

COLL = "documents"


def _clients(ctx: Context):
    if "qdrant" not in ctx.cache:
        s = settings(ctx.cfg)
        rr = Reranker(s["rerank"]) if (s.get("rerank") or {}).get("collections") else None
        ctx.cache["qdrant"] = (Qdrant(s["qdrant"], s.get("qdrant_key", "")), Embedder(s["embed"], s["dim"], s["batch"]), rr, s)
    return ctx.cache["qdrant"]


def _flt(ctx: Context, extra: dict | None = None) -> dict:
    f = default_filter(COLL, extra or {})                    # 현행(status = 현행) 필터 포함
    f["must"].append({"key": "site", "match": {"any": [ctx.scope.site]}})
    return f


def search_docs(ctx: Context, query: str, k: int = 5, doc_id: str | None = None) -> dict:
    if not query or not query.strip():
        raise ToolError("invalid_args", "query 필요")
    k = max(1, min(int(k), 20))
    q, emb, rr, _ = _clients(ctx)
    try:
        hits = retrieve(q, rr, COLL, emb([query])[0], query, k * 4, _flt(ctx, {"doc_id": doc_id} if doc_id else None))
    except RuntimeError as e:
        raise ToolError("unavailable", str(e)[:300]) from e
    rows, seen = [], set()
    for h in hits:
        p = h["payload"]
        key = (p["doc_id"], p.get("chunk"))
        if key in seen:
            continue
        seen.add(key)
        rows.append({"doc_id": p["doc_id"], "version": p.get("version"), "status": p.get("status"), "title": p.get("title"),
                     "section": p.get("section"), "chunk": p.get("chunk"), "score": round(h.get("score") or 0, 4),
                     "text": p.get("text", ""), "iris": (p.get("iris") or [])[:10]})
        if len(rows) >= k:
            break
    return result(rows, {"store": "벡터 색인(Qdrant documents, S8)", "filter": "현행 판·허용 사업장",
                         "cite": [f"{r['doc_id']} v{r['version']} · {r['section']}" for r in rows]},
                  ctx.scope.describe(), len(hits) > len(rows) and len(rows) >= k)


def _chunks(ctx: Context, doc_id: str) -> list[dict]:
    q, _, _, _ = _clients(ctx)
    out, off = [], None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": False, "filter": _flt(ctx, {"doc_id": doc_id})}
        if off is not None:
            body["offset"] = off
        try:
            r = q.req("POST", f"/collections/{COLL}/points/scroll", body)
        except RuntimeError as e:
            raise ToolError("unavailable", str(e)[:300]) from e
        out += [p["payload"] for p in r["points"]]
        off = r.get("next_page_offset")
        if off is None:
            return sorted(out, key=lambda p: (p.get("version", ""), p.get("chunk", 0)))


def get_clause(ctx: Context, doc_id: str, clause: str) -> dict:
    """현행 판 청크를 이어 붙여 절 제목(N. …) 경계로 자른다 — 청크 안의 [절 제목] 표시(S8 분할 규칙)를 쓴다."""
    parts = _chunks(ctx, doc_id)
    if not parts:
        raise ToolError("not_found", f"문서 {doc_id}의 현행 판이 없음(또는 허용 범위 밖)")
    secs: list[list] = []                   # [제목, 본문 줄]
    for p in parts:
        lines = p.get("text", "").split("\n")[1:]          # 첫 줄은 [제목 문서 판 · 절] 머리
        cur = p.get("section") or ""
        if not secs or secs[-1][0] != cur:
            secs.append([cur, []])
        for ln in lines:
            m = re.fullmatch(r"\[(.+)\]", ln.strip())
            if m:
                secs.append([m.group(1), []])
            else:
                secs[-1][1].append(ln)
    want = str(clause).strip().rstrip(".")
    hit = [s for s in secs if re.match(rf"^{re.escape(want)}(\.|\s|$)", s[0])]
    if not hit:
        raise ToolError("not_found", f"{doc_id}에 {clause}절 없음", sections=[s[0] for s in secs if s[0]])
    title = hit[0][0]
    body = "\n".join(ln for s in secs if s[0] == title for ln in s[1]).strip()
    meta = parts[0]
    return result([{"doc_id": doc_id, "version": meta.get("version"), "status": meta.get("status"), "title": meta.get("title"),
                    "clause": title, "text": body}],
                  {"store": "벡터 색인(Qdrant documents, S8) — 현행 판", "cite": f"{doc_id} v{meta.get('version')} {title}",
                   "source": f"mapping/{ctx.cfg.ent.lower()}/sop/{doc_id}_v{meta.get('version')}.md"},
                  ctx.scope.describe(), False)


TOOLS = {"search_docs": search_docs, "get_clause": get_clause}
