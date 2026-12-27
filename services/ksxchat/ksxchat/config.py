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
    tool_llm: LLM | None = None   # 결정 #144: 도구 단계 모델(chat.llm.tool_model) — 없으면 한 모델로


def api_of(mconf: dict, env) -> str:
    """호출 형식 — KSX_LLM_API가 있으면 그것, KSX_LLM_URL로 주소를 바꿨으면(모의 LLM·vLLM 터널) OpenAI 호환(chat), 아니면 모델 표(결정 #142)."""
    return env("KSX_LLM_API") or ("chat" if env("KSX_LLM_URL") else (mconf.get("api") or "chat"))


def llm_for(raw: dict, name: str, env_override: bool = True) -> LLM:
    """모델 표의 이름 하나 → LLM. 판정 모델(결정 #93)처럼 측정 모델과 다른 모델을 같은 표에서 고를 때도 쓴다."""
    lc = (raw.get("chat") or {}).get("llm") or {}
    mconf = (lc.get("models") or {}).get(name) or {}
    env = os.environ.get if env_override else (lambda k, d=None: d)
    return LLM(url=env("KSX_LLM_URL") or mconf.get("url") or lc.get("url", "http://localhost:8000/v1"),
               model=env("KSX_LLM_SERVED") or mconf.get("served_name") or name,
               api_key=os.environ.get(mconf.get("key_env") or "KSX_LLM_API_KEY", "") or (env("KSX_LLM_API_KEY", "") or ""),
               temperature=float(lc.get("temperature", 0)), max_tokens=int(mconf.get("max_tokens") or lc.get("max_tokens", 1500)),
               timeout=int(mconf.get("timeout") or lc.get("timeout", 120)), total_timeout=int(mconf.get("total_timeout") or lc.get("total_timeout") or 0),
               extra=dict(mconf.get("request") or {}), omit=tuple(mconf.get("omit") or ()), token_param=mconf.get("token_param") or "max_tokens",
               api=api_of(mconf, env), cache=bool(mconf.get("cache", True)))


def tool_model_name(raw: dict, model: str, environ=None) -> str:
    """도구 단계 모델 이름(결정 #144) — KSX_TOOL_MODEL(none·off·0이면 끔, 비면 계획) > chat.llm.tool_model.
    주소를 바꿨으면(KSX_LLM_URL — 모의 LLM·vLLM 터널) 끈다: 한 서버의 한 모델로 잰다. 답 모델과 같으면 끔."""
    env = os.environ if environ is None else environ
    lc = (raw.get("chat") or {}).get("llm") or {}
    name = env.get("KSX_TOOL_MODEL") or lc.get("tool_model") or ""
    if name in ("none", "off", "0") or env.get("KSX_LLM_URL") or name == model:
        return ""
    return name if name in (lc.get("models") or {}) else ""


def load(plan: str, repo: str) -> ChatConfig:
    cfg = load_config(plan, repo)
    c = cfg.raw.get("chat") or {}
    lc = c.get("llm") or {}
    models = lc.get("models") or {}
    name = os.environ.get("KSX_LLM_MODEL") or lc.get("model", "")
    mconf = models.get(name) or {}
    # 결정 #80: 상용 API 모델은 모델 표에 url·key_env(키를 담은 환경변수 이름)·omit·token_param·max_tokens를 둔다.
    # 주소는 KSX_LLM_URL(비어 있지 않을 때) > 모델 표 url > chat.llm.url. 키는 파일에 쓰지 않고 환경변수(.env)로만.
    llm = LLM(url=os.environ.get("KSX_LLM_URL") or mconf.get("url") or lc.get("url", "http://localhost:8000/v1"),
              model=os.environ.get("KSX_LLM_SERVED") or mconf.get("served_name") or name,
              api_key=os.environ.get(mconf.get("key_env") or "KSX_LLM_API_KEY", "") or os.environ.get("KSX_LLM_API_KEY", ""),
              temperature=float(lc.get("temperature", 0)), max_tokens=int(mconf.get("max_tokens") or lc.get("max_tokens", 1500)),
              timeout=int(mconf.get("timeout") or lc.get("timeout", 120)), total_timeout=int(mconf.get("total_timeout") or lc.get("total_timeout") or 0), extra=dict(mconf.get("request") or {}),
              omit=tuple(mconf.get("omit") or ()), token_param=mconf.get("token_param") or "max_tokens",
              api=api_of(mconf, os.environ.get), cache=bool(mconf.get("cache", True)))
    kc = c.get("keycloak") or {}
    public = os.environ.get("KSX_KC_PUBLIC") or kc.get("public", "http://localhost:8180")
    realm = kc.get("realm", "ksx")
    issuer = f"{public.rstrip('/')}/realms/{realm}"
    internal = os.environ.get("KSX_KC_INTERNAL") or kc.get("internal", public)
    as_of = os.environ.get("KSX_AS_OF") or (cfg.raw.get("mcp") or {}).get("as_of") or (cfg.raw.get("eval") or {}).get("as_of", "")
    return ChatConfig(plan, repo, cfg.raw, llm, Settings.from_plan(cfg.raw, name), as_of, cfg.ent,
                      (cfg.raw.get("sync") or {}).get("site", "HQ"), os.environ.get("KSX_CHAT_HUB") or c.get("hub", "stdio"),
                      issuer, f"{internal.rstrip('/')}/realms/{realm}/protocol/openid-connect/certs",
                      kc.get("clients", ["ksx-portal", "ksx-cli"]), public, realm, kc.get("portal_client", "ksx-portal"),
                      (llm_for(cfg.raw, tm) if (tm := tool_model_name(cfg.raw, name)) else None))


def hint_fn(plan: str, repo: str, k: int = 5):
    """질문 → 관련 명사 후보(벡터 색인 noun_cards). 임베딩 서버가 없으면 None(해석 보조 없이 진행)."""
    from ksxkg.sync import Embedder, Qdrant, settings
    cfg = load_config(plan, repo)
    s = settings(cfg)
    if not s.get("embed") or not s.get("qdrant"):
        return None
    q, emb = Qdrant(s["qdrant"], s.get("qdrant_key", "")), Embedder(s["embed"], s["dim"], s["batch"])

    def fn(question: str, plants: list[str] | None = None) -> list[str]:
        vec = emb([question])[0]
        hits = q.search("noun_cards", vec, k, None)
        out = [f"{h['payload'].get('noun')}({h['payload'].get('ko')})" for h in hits]
        # 개체 값 후보(nodes 색인) — 질문의 말 → 원장 값(1회차 Q-SC01-03: 'CNC 가공' → Operation:P200을 몰라 공정명 LIKE로 0행).
        # 범위 밖 공장의 개체는 알려 주지 않는다(plant 없는 개체 = 사업장 공통). 색인이 없으면 명사 후보만.
        try:
            vals = []
            for h in q.search("nodes", vec, 8, None):
                pl = h.get("payload") or {}
                if plants and pl.get("plant") and pl["plant"] not in plants:
                    continue
                if pl.get("key"):                                    # key = 명사:식별값(예: Operation:P200)
                    vals.append(f"값 {pl['key']}" + (f"({pl['name']})" if pl.get("name") else ""))
            out += vals[:3]
        except Exception:  # noqa: BLE001
            pass
        return out
    return fn
