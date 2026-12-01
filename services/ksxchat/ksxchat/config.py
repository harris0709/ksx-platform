"""대화 서버 설정 — s9_plan.yaml chat 절 + 환경 변수(비밀·주소는 환경 변수가 우선)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from ksxkg.base import load_config

from .llm import LLM
from .pipeline import Settings


@dataclass
class ChatConfig:
    plan: str
    repo: str
    raw: dict
    llm: LLM
    settings: Settings
    as_of: str
    ent: str
    site: str
    hub: str                  # stdio(운영) | local(같은 프로세스)
    issuer: str
    jwks: str
    clients: list
    public_kc: str            # 브라우저가 쓰는 Keycloak 주소
    realm: str
    portal_client: str


def load(plan: str, repo: str) -> ChatConfig:
    cfg = load_config(plan, repo)
    c = cfg.raw.get("chat") or {}
    lc = c.get("llm") or {}
    models = lc.get("models") or {}
    name = os.environ.get("KSX_LLM_MODEL") or lc.get("model", "")
    mconf = models.get(name) or {}
    llm = LLM(url=os.environ.get("KSX_LLM_URL") or lc.get("url", "http://localhost:8000/v1"),
              model=mconf.get("served_name") or name, api_key=os.environ.get("KSX_LLM_API_KEY", ""),
              temperature=float(lc.get("temperature", 0)), max_tokens=int(lc.get("max_tokens", 1500)),
              timeout=int(lc.get("timeout", 120)), extra=dict(mconf.get("request") or {}))
    kc = c.get("keycloak") or {}
    public = os.environ.get("KSX_KC_PUBLIC") or kc.get("public", "http://localhost:8180")
    realm = kc.get("realm", "ksx")
    issuer = f"{public.rstrip('/')}/realms/{realm}"
    internal = os.environ.get("KSX_KC_INTERNAL") or kc.get("internal", public)
    as_of = os.environ.get("KSX_AS_OF") or (cfg.raw.get("mcp") or {}).get("as_of") or (cfg.raw.get("eval") or {}).get("as_of", "")
    return ChatConfig(plan, repo, cfg.raw, llm, Settings.from_plan(cfg.raw), as_of, cfg.ent,
                      (cfg.raw.get("sync") or {}).get("site", "HQ"), os.environ.get("KSX_CHAT_HUB") or c.get("hub", "stdio"),
                      issuer, f"{internal.rstrip('/')}/realms/{realm}/protocol/openid-connect/certs",
                      kc.get("clients", ["ksx-portal", "ksx-cli"]), public, realm, kc.get("portal_client", "ksx-portal"))


def hint_fn(plan: str, repo: str, k: int = 5):
    """질문 → 관련 명사 후보(벡터 색인 noun_cards). 임베딩 서버가 없으면 None(해석 보조 없이 진행)."""
    from ksxkg.sync import Embedder, Qdrant, settings
    cfg = load_config(plan, repo)
    s = settings(cfg)
    if not s.get("embed") or not s.get("qdrant"):
        return None
    q, emb = Qdrant(s["qdrant"], s.get("qdrant_key", "")), Embedder(s["embed"], s["dim"], s["batch"])

    def fn(question: str) -> list[str]:
        hits = q.search("noun_cards", emb([question])[0], k, None)
        return [f"{h['payload'].get('noun')}({h['payload'].get('ko')})" for h in hits]
    return fn
