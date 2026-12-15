"""MCP 도구 공통 — 설정·범위(토큰 클레임)·출력 형식·오류·인자 검증 (구현안내서 12.2·12.4, S9 D-4·D-5).

모든 도구는 같은 모양으로 돌려준다:  {rows, provenance, scope, truncated}
  rows        결과 행(사전 목록)
  provenance  근거 — 저장소·질의·규칙·문서 판 등(답변에 출처로 인용)
  scope       이번 호출에 적용된 범위(기업·사업장·허용 공장) — 모델이 쓴 범위 조건은 무시한다
  truncated   행 수 제한으로 잘렸는지

범위는 도구 인자로 받지 않는다. 호출자(④ 대화 서버)가 검증한 토큰 클레임을 Context에 넣어 준다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field

import yaml

from ksxkg.base import Config, DbError, load_config

ERROR_CODES = ("invalid_args", "unknown_kpi", "scope_denied", "write_denied", "not_found", "unavailable")


class ToolError(Exception):
    """도구 오류 — code는 계약(tool_contract.yaml)의 오류 코드."""

    def __init__(self, code: str, message: str, **detail):
        assert code in ERROR_CODES, code
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail

    def as_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, **self.detail}}


_SRC_NAME = re.compile(r"\b(?:erp|mes|qms|stg)\.\w+(?:\s*,\s*)?")
_SRC_ASSIGN = re.compile(r"\s*,?\s*\b[a-z]+(?:_[a-z]+)+\s*=\s*\w+")
_SRC_ARROW = re.compile(r"\s*←\s*[a-z][a-z_]*(?:\s*[+\-]\s*[a-z][a-z_]*)*\b")
_SRC_COL = re.compile(r"\s*\((?:=\s*)?[a-z][a-z]*_[a-z_]+\)")


def business_text(text: str) -> str:
    """모델에게 가는 설명 글에서 원천 시스템의 테이블·열 이름을 뺀다 — 원칙 D5(결정 #72): 답은 업무 용어로. 모델은 본 이름을
    그대로 답에 옮겼다(⑥ 2026-12-15 gpt-oss Q-SC02-13 "ERP tb_pp_mo" — 데이터 사전의 '원천: ERP 생산오더(erp.tb_pp_mo)').
    시스템 구분(ERP·MES)과 업무 이름은 남기고, 원천 코드 값(A101·IMP1)은 대응표(id_map)로만 준다."""
    if not isinstance(text, str):
        return text
    t = _SRC_NAME.sub("", text)
    t = _SRC_ARROW.sub("", t)
    t = _SRC_COL.sub("", t)
    t = _SRC_ASSIGN.sub("", t)
    lead = t[:len(t) - len(t.lstrip())]                       # 들여쓰기(사전 항목)는 그대로
    t = re.sub(r"\s*\(\s*\)", "", t)
    return lead + re.sub(r"(?<=\S)\s{2,}", " ", t.strip())


_SNAKE = re.compile(r"(?<![\w.])(?!ksx_)[a-z]+(?:_[a-z0-9]+)+(?![\w])")


def dictionary_text(text: str) -> str:
    """데이터 사전 항목용 — business_text에 더해 원천 열 이름(소문자 snake: cur_qty·trk_out_id)도 뺀다. 도구 이름(ksx_…)은 둔다."""
    t = _SNAKE.sub("", business_text(text))
    t = re.sub(r"\(\s*[,·]\s*", "(", t)
    t = re.sub(r"\s*[,·]\s*\)", ")", t)
    t = re.sub(r"\s+([,.)])", r"\1", t)
    return business_text(t)


def _business(obj, key: str = ""):
    if key in ("sql", "id_map"):
        return obj
    if isinstance(obj, str):
        return business_text(obj)
    if isinstance(obj, dict):
        return {k: _business(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_business(v, key) for v in obj]
    return obj


def result(rows: list[dict], provenance: dict | list, scope: dict, truncated: bool = False) -> dict:
    return {"rows": rows, "provenance": _business(provenance), "scope": scope, "truncated": bool(truncated)}


# ------------------------------------------------------------------ 범위(클레임 → 정책)
@dataclass
class Scope:
    """검증된 토큰 클레임(Keycloak: enterpriseId·siteId·plants|plantId·roles)에서 만든 범위.
    OPA ksx.authz(infra/docker-compose/opa/policies/ksx/authz.rego)와 같은 규칙 — OPA_URL이 있으면 OPA에 묻는다."""
    enterprise: str
    site: str
    plants: tuple[str, ...]
    roles: tuple[str, ...] = ()
    graph_base: str = ""
    graphs: frozenset = field(default_factory=frozenset)       # 허용 Named Graph(정확 일치)
    prefixes: tuple[str, ...] = ()                              # 허용 접두(뒤가 한 단계)
    keys: tuple[str, ...] = ()                                  # 허용 범위 키(기업 공통·사업장 공통·공장)

    @classmethod
    def from_claims(cls, claims: dict, graph_base: dict[str, str], auditor_role: str = "auditor",
                    opa_url: str = "") -> "Scope":
        ent, site = str(claims.get("enterpriseId") or ""), str(claims.get("siteId") or "")
        plants = {p for p in (claims.get("plants") or []) if isinstance(p, str) and p}
        if isinstance(claims.get("plantId"), str) and claims["plantId"]:
            plants.add(claims["plantId"])
        roles = tuple(sorted(r for r in (claims.get("roles") or []) if isinstance(r, str)))
        base = graph_base.get(ent, "")
        if not (ent and site and plants and base):
            raise ToolError("scope_denied", "클레임이 불완전하거나 기업의 그래프 주소가 없음 — 기본 거부",
                            missing=[k for k, v in (("enterpriseId", ent), ("siteId", site), ("plants", plants),
                                                    ("graph_base", base)) if not v])
        if opa_url:
            return cls._from_opa(opa_url, claims, ent, site, tuple(sorted(plants)), roles, base)
        enc = lambda s: re.sub(r"[^A-Za-z0-9_.~-]", lambda m: "%%%02X" % ord(m.group()), s)   # noqa: E731
        keys = [enc(ent), f"{enc(ent)}/{enc(site)}/{enc(site)}"] + [f"{enc(ent)}/{enc(site)}/{enc(p)}" for p in sorted(plants)]
        graphs = {f"{base}tbox/ksx9101", f"{base}tbox/inference", f"{base}shapes", f"{base}codelist",
                  f"{base}tbox/ext/{enc(ent)}"}
        graphs |= {f"{base}{k}" for k in keys} | {f"{base}quality/{k}" for k in keys}
        prefixes = [f"{base}inferred/{k}/" for k in keys]
        if auditor_role in roles:
            prefixes.append(f"{base}bod/")
        return cls(ent, site, tuple(sorted(plants)), roles, base, frozenset(graphs), tuple(prefixes), tuple(keys))

    @classmethod
    def _from_opa(cls, url, claims, ent, site, plants, roles, base) -> "Scope":
        import urllib.request
        req = urllib.request.Request(url.rstrip("/") + "/v1/data/ksx/authz", method="POST",
                                     data=json.dumps({"input": {"claims": claims}}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            res = json.load(r).get("result") or {}
        return cls(ent, site, plants, roles, base, frozenset(res.get("graphs") or []),
                   tuple(res.get("graph_prefixes") or []), tuple(sorted(res.get("scopes") or [])))

    def allow_graph(self, g: str) -> bool:
        if g in self.graphs:
            return True
        for pre in self.prefixes:
            if g.startswith(pre):
                rest = g[len(pre):]
                if rest and "/" not in rest and ".." not in rest:
                    return True
        return False

    @property
    def session(self) -> dict:
        """원장 RLS 세션 변수(OPA ledger_session과 같음)."""
        return {"app.enterprise_id": self.enterprise, "app.site_id": self.site, "app.plant_ids": ",".join(self.plants)}

    def describe(self) -> dict:
        return {"enterprise": self.enterprise, "site": self.site, "plants": list(self.plants)}


# ------------------------------------------------------------------ 설정·실행 문맥
@dataclass
class Context:
    cfg: Config                  # ksxkg 설정(원장 조회 계정·Fuseki·Qdrant·임베딩 — s9_plan → s8 → … 상속)
    mcp: dict                    # s9_plan.yaml mcp 절
    scope: Scope
    cache: dict = field(default_factory=dict)

    @property
    def repo(self) -> str:
        return self.cfg.repo

    @property
    def as_of(self) -> str:
        """기준 시각 — 실습 데이터는 고정 시각(평가 세트 as_of), 운영은 비워 두면 현재 시각."""
        return str(self.mcp.get("as_of") or "")

    def path(self, p: str) -> str:
        return p if os.path.isabs(p) else os.path.join(self.cfg.repo, p)

    def sql_now(self) -> str:
        return f"timestamp '{self.as_of}'" if self.as_of else "localtimestamp"


def load(plan: str, repo: str, claims: dict, opa_url: str = "") -> Context:
    cfg = load_config(plan, repo)
    m = dict(cfg.raw.get("mcp") or {})
    if not m.get("as_of"):
        m["as_of"] = os.environ.get("KSX_AS_OF") or (cfg.raw.get("eval") or {}).get("as_of", "")
    p = os.path.join(repo, m.get("opa_config", "infra/docker-compose/opa/policies/ksx/config/data.json"))
    oc = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}      # OPA data.ksx.config와 같은 파일
    scope = Scope.from_claims(claims, m.get("graph_base") or oc.get("graph_base") or {},
                              auditor_role=oc.get("auditor_role", "auditor"),
                              opa_url=opa_url or os.environ.get("OPA_URL", ""))
    return Context(cfg, m, scope)


def claims_for(ent: str, site: str, plants: list[str], roles: list[str] | None = None) -> dict:
    return {"enterpriseId": ent, "siteId": site, "plants": list(plants), "roles": list(roles or [])}


# ------------------------------------------------------------------ 원장(조회 계정 + 세션 범위)
def ledger_rows(ctx: Context, sql: str, *, read_only: bool = True, extra: str = "", timeout_ms: int = 30000) -> list[dict]:
    """조회 계정으로 범위 세션 변수를 걸고 SELECT 하나를 실행 → 행 목록(JSON 값).
    읽기 전용 트랜잭션 + 문장 시간 제한. RLS가 행을 거른다(도구 코드에 범위 조건을 쓰지 않는다)."""
    dsn = ctx.cfg.reader
    pre = "".join(f"select set_config('{k}', '{v.replace(chr(39), chr(39) * 2)}', true);\n"
                  for k, v in ctx.scope.session.items())
    body = sql.strip().rstrip(";")
    q = ("begin" + (" read only" if read_only else "") + ";\n"
         f"set local statement_timeout = {int(timeout_ms)};\n{pre}{extra}"
         f"select coalesce(json_agg(row_to_json(__r)), '[]') from ({body}) __r;\nrollback;\n")
    p = subprocess.run(["psql", *dsn.args(), "-A", "-t", "-q", "-f", "-"], input=q, capture_output=True, text=True,
                       env=dsn.environ())
    if p.returncode != 0:
        raise DbError((p.stderr or p.stdout).strip()[-1500:])
    lines = [x for x in p.stdout.strip().splitlines() if x.strip()]
    return json.loads(lines[-1]) if lines else []


def db_error(e: DbError) -> ToolError:
    """원장 오류 → 계약 오류 코드."""
    m = str(e)
    if "read-only transaction" in m or "cannot execute" in m and "read-only" in m:
        return ToolError("write_denied", "읽기 전용 — 쓰기 질의 거부")
    if "permission denied" in m:
        return ToolError("scope_denied", "권한 없음 — 허용되지 않은 스키마·테이블")
    if "statement timeout" in m:
        return ToolError("invalid_args", "질의 시간 제한 초과 — 조건을 좁혀 다시")
    line = next((x for x in m.splitlines() if "ERROR" in x), m.splitlines()[0] if m else "")
    return ToolError("invalid_args", "질의 오류: " + line.split("ERROR:", 1)[-1].strip()[:300])


def yaml_load(path: str):
    return yaml.safe_load(open(path, encoding="utf-8"))


def cleansing_notice(ctx: Context, nouns, where: str | None = None) -> dict | None:
    """0행 결과의 명사(표)에 S3 정제로 보정·격리된 원천 행이 있으면 건수를 알린다 — 원장에는 이미 고친 값만 있어
    원천 문제(고아 참조·단위 오류 값 …)를 원장 조회로 물으면 0행 → '없음'이 된다(1회차 Q-SC02-13·Q-SC03-07, 2026-12-06).
    where: row_data 조건(예: 파라미터 하나). 정제 기록을 읽을 수 없으면 None(안내일 뿐 — 결과는 그대로)."""
    names = sorted({n for n in nouns if n and re.fullmatch(r"\w+", n)})
    if not names:
        return None
    vals = ", ".join("'" + n + "'" for n in names)
    sql = (f"select split_part(model, '_', 1) as noun, rule_id, action, count(*) as n from audit.cleansing_history "
           f"where split_part(model, '_', 1) in ({vals})" + (f" and {where}" if where else "") + " group by 1, 2, 3 order by 1, 2")
    try:
        rows = ledger_rows(ctx, sql)
    except Exception:  # noqa: BLE001 — 안내일 뿐
        return None
    if not rows:
        return None
    tot = sum(int(r["n"]) for r in rows)
    first = rows[0]
    return {"rows": rows, "note": f"이 0행은 정제 후 원장 기준 — S3 정제로 원천 {tot}행이 보정·격리됨("
            + ", ".join(f"{r['noun']} {r['rule_id']} {r['action']} {r['n']}행" for r in rows[:6])
            + f"). 원천의 문제(고아 참조·이상값 등)를 묻는 질문이면 get_cleansing_history(noun='{first['noun']}')로 확인한다"}
