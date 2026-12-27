"""ksx-ledger — 원장(PostgreSQL) 조회 도구 (구현안내서 표 30, S9 D-4·D-9).

  sql_query               생성 SQL — 검증(구문·어휘·안전·권한) 후 조회 계정 + RLS로 실행
  get_struct              헤더+라인 구조체(수주·구매발주·BOM·라우팅·납품 …)를 키로
  get_bom_tree            BOM 다단 전개(기준 시각에 유효한 BOM 라인)
  get_cleansing_history   S3 정제 기록(격리·보정·참조 비움) + 정제 규칙의 판단·결정 사유

조회 계정(ksx_reader)은 읽기 전용(default_transaction_read_only)·stg/xfm 권한 없음·RLS 적용(S9 D-5).
도구는 범위 조건을 SQL에 쓰지 않는다 — 세션 변수만 걸고 RLS가 거른다.
"""
from __future__ import annotations

import difflib
import json
import re
from datetime import date, timedelta

from ksxkg.base import DbError

from .core import Context, ToolError, cleansing_notice, db_error, ledger_rows, result, yaml_load

WRITE = re.compile(r"\b(insert|update|delete|merge|truncate|alter|drop|create|grant|revoke|copy|vacuum|analyze|"
                   r"reindex|cluster|lock|comment|call|do|set|reset|refresh|listen|notify|prepare|execute|discard)\b", re.I)
DML = re.compile(r"\b(insert\s+into|update\s+[\w\"]|delete\s+from|merge\s+into|truncate\b|alter\s+\w|drop\s+\w|create\s+\w|"
                 r"grant\s+\w|revoke\s+\w|copy\s+[\w\"(]|for\s+(no\s+key\s+)?update\b|for\s+share\b)", re.I)
DANGER = re.compile(r"\b(set_config|pg_\w+|dblink\w*|lo_\w+|query_to_xml\w*|current_setting\s*\(\s*'(?!app\.)|txid_\w+|"
                    r"nextval|setval|pg_sleep)\s*\(", re.I)
SCHEMA_REF = re.compile(r'(?<![\w."])("?)([A-Za-z_][\w]*)\1\s*\.\s*"?[A-Za-z_]', re.S)
ALLOWED_SCHEMAS = {"ksx", "ext"}
DEFAULT_LIMIT, MAX_LIMIT = 200, 1000


def _strip(sql: str) -> str:
    """문자열·주석·따옴표 식별자를 지운 뼈대(키워드 검사용)."""
    s = re.sub(r"--[^\n]*", " ", sql)
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    s = re.sub(r"\$(\w*)\$.*?\$\1\$", "''", s, flags=re.S)
    s = re.sub(r"'(?:''|[^'])*'", "''", s)
    return s


def catalog(ctx: Context) -> dict:
    """원장 카탈로그 {schema.table: [cols]} — 조회 계정이 볼 수 있는 ksx·ext만(어휘 검사·유사 이름 제안)."""
    if "ledger_catalog" not in ctx.cache:
        rows = ledger_rows(ctx, "select table_schema || '.' || table_name as t, string_agg(column_name, ',' order by ordinal_position) as c "
                                "from information_schema.columns where table_schema in ('ksx', 'ext') group by 1")
        ctx.cache["ledger_catalog"] = {r["t"]: r["c"].split(",") for r in rows}
    return ctx.cache["ledger_catalog"]


KEYWORDS = set("""select from where join inner left right full outer cross natural on using and or not null is in like ilike
between group by order having limit offset as case when then else end distinct union all intersect except with asc desc nulls first
last count sum avg min max coalesce nullif cast extract epoch interval date time timestamp true false exists any some filter over
partition rows range lateral values round abs greatest least now current_date current_timestamp to_char date_trunc string_agg
array_agg row_number rank lag lead hour minute second day month year""".split())
TOKEN = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|::\s*[A-Za-z_]\w*|[A-Za-z_]\w*|\s+|.", re.S)


IDENT = re.compile(r'[A-Za-z_]\w*|"(?:""|[^"])+"')
CLAUSE_END = {"where", "group", "order", "having", "limit", "offset", "union", "intersect", "except", "on", "using", "join",
              "inner", "left", "right", "full", "cross", "natural", "lateral", "window", "fetch", "for", "returning"}


def _name(tk: str) -> str:
    return tk[1:-1].replace('""', '"') if tk.startswith('"') else tk


def resolve_idents(sql: str, cat: dict) -> tuple[str, list[str]]:
    """원장 이름 해석 계층(1-3 근본 조치, 2026-12-03 B안) — 모델이 이름을 어떻게 쓰든 원장의 실제 표기로 맞춘다.
    원인: 표준(테이블정의서) 이름이 PascalCase라 PostgreSQL에서는 큰따옴표가 필요한데(ksx."Lot"."LotID") 모델은 흔히
    ksx.Lot·lotid·"LotId"로 쓴다. SQL을 토큰과 구조(FROM·JOIN 테이블, 테이블·열·CTE·부분 질의 별칭)로 읽고,
      · 스키마.테이블 → 그 스키마의 테이블 이름(대소문자 무시)
      · 열 → 이 SQL이 쓴 테이블들의 열 이름에서만(다른 테이블의 같은 소문자 이름과 섞지 않음, 두 표기가 겹치면 그대로)
      · 따옴표를 붙였지만 대소문자가 틀린 이름("LotId")도 고침
      · 별칭·함수 이름·형 변환·문자열·주석·예약어는 건드리지 않음
    돌려주는 값: (고친 SQL, 고친 목록 ["ksx.Lot → ksx.\"Lot\"", …]) — 목록은 측정용(provenance.identifiers_fixed)."""
    tables: dict[str, dict[str, str]] = {}              # schema → {소문자: 실제}
    for full in cat:
        sch, t = full.split(".", 1)
        tables.setdefault(sch.lower(), {})[t.lower()] = t
    any_table = {}
    for sch in ("ksx", "ext"):
        for k, v in (tables.get(sch) or {}).items():
            any_table.setdefault(k, (sch, v))
    toks = TOKEN.findall(sql)
    sig = [i for i, t in enumerate(toks) if not t.isspace() and not t.startswith("--") and not t.startswith("/*")]
    pos = {i: n for n, i in enumerate(sig)}

    def at(n):
        return toks[sig[n]] if 0 <= n < len(sig) else ""

    def low(tk):
        return _name(tk).lower() if IDENT.fullmatch(tk) else ""

    # 1) 구조: 쓴 테이블·별칭
    used, aliases = [], set()
    for n in range(len(sig)):
        w = low(at(n))
        if w in ("from", "join") or (at(n) == "," and _in_from(sig, toks, n)):
            k = n + 1
            if at(k) == "(":
                continue
            sch, tb = None, low(at(k))
            if at(k + 1) == "." and IDENT.fullmatch(at(k + 2) or ""):
                sch, tb, k = low(at(k)), low(at(k + 2)), k + 2
            hit = (tables.get(sch) or {}).get(tb) if sch else (any_table.get(tb) or (None, None))[1]
            if hit:
                used.append((sch or any_table[tb][0], hit))
            k += 1
            if low(at(k)) == "as":
                k += 1
            a = low(at(k))
            if a and a not in KEYWORDS and a not in CLAUSE_END and at(k + 1) != ".":
                aliases.add(a)
        elif w == "as" and IDENT.fullmatch(at(n + 1) or "") and at(n + 2) != "(":
            aliases.add(low(at(n + 1)))                          # 열·부분 질의 별칭
        elif at(n) == ")" and IDENT.fullmatch(at(n + 1) or "") and low(at(n + 1)) not in KEYWORDS | CLAUSE_END \
                and at(n + 2) != "(":
            aliases.add(low(at(n + 1)))                          # (부분 질의) x
        elif IDENT.fullmatch(at(n) or "") and low(at(n + 1)) == "as" and at(n + 2) == "(" and \
                (low(at(n - 1)) == "with" or at(n - 1) == ","):
            aliases.add(low(at(n)))                              # WITH x AS (
    cols: dict[str, set] = {}
    for sch, t in used or [(f.split(".", 1)[0], f.split(".", 1)[1]) for f in cat]:
        for c in cat.get(f"{sch}.{t}") or []:
            cols.setdefault(c.lower(), set()).add(c)
    tabs = {t.lower(): t for _, t in used} or {k: v for k, (_, v) in any_table.items()}

    # 2) 고치기
    fixes = []
    for n, i in enumerate(sig):
        tk = toks[i]
        if not IDENT.fullmatch(tk):
            continue
        quoted, name = tk.startswith('"'), _name(tk)
        lw = name.lower()
        if not quoted and lw in KEYWORDS:
            continue
        if at(n + 1) == "(" and not quoted:
            continue                                             # 함수
        real = None
        if at(n - 1) == "." and low(at(n - 2)) in tables:        # 스키마.테이블
            real = tables[low(at(n - 2))].get(lw)
        elif lw in ("ksx", "ext") and at(n + 1) == ".":
            real = lw
        elif at(n + 1) == "." and (lw in aliases or lw in tabs):  # 한정자: 별칭은 그대로, 테이블 이름은 맞춤
            real = None if lw in aliases else tabs.get(lw)
        elif at(n - 1) == "." or lw not in aliases:
            got = cols.get(lw) or set()
            real = next(iter(got)) if len(got) == 1 else (tabs.get(lw) if low(at(n - 1)) in ("from", "join") else None)
        if not real:
            continue
        want = real if real == real.lower() and real.isidentifier() and lw not in KEYWORDS else f'"{real}"'
        if tk != want and not (not quoted and want == real and name == real):
            toks[i] = want
            fixes.append(f"{tk} → {want}")
    return "".join(toks), fixes


def _in_from(sig, toks, n) -> bool:
    """n번째 쉼표가 FROM 목록 안인지(FROM a, b)."""
    depth = 0
    for k in range(n - 1, -1, -1):
        t = toks[sig[k]]
        if t == ")":
            depth += 1
        elif t == "(":
            if depth == 0:
                return False
            depth -= 1
        elif depth == 0 and IDENT.fullmatch(t):
            w = _name(t).lower()
            if w == "from":
                return True
            if w in ("select", "where", "on", "group", "order", "having", "by"):
                return False
    return False


def fix_idents(sql: str, cat: dict) -> str:
    """resolve_idents의 SQL만(이전 이름 호환)."""
    return resolve_idents(sql, cat)[0]

EQ_LIT = re.compile(r'"(\w+)"\s*(?:=|<>|!=)\s*\'([^\']*)\'')
# 값 목록만 — "열" IN (SELECT … WHERE "다른 열" = '값')의 값을 바깥 열의 값으로 보던 문제(4회차 Q-SC01-18: 'RETIRED'를 PersonInChargeID 값으로)
IN_LIT = re.compile(r'"(\w+)"\s+(?:not\s+)?in\s*\(\s*(\'[^\']*\'(?:\s*,\s*\'[^\']*\')*)\s*\)', re.I)
LIKE_LIT = re.compile(r'"(\w+)"\s+(i?like)\s+\'([^\']*)\'', re.I)   # 1회차 Q-SC01-03: 공정명 LIKE '%CNC%' 0행을 '없음'으로


def source_code_literals(ctx: Context, sql: str) -> list[str]:
    """SQL 조건의 코드 값 중 원천 코드(현장 시스템 코드)를 찾는다 — 원장에는 S2 표준 코드가 들어 있어 0행·오답이 된다.
    코드 그룹 안에서만 본다: 그 그룹의 표준 값이 아니고 원천 코드로만 있는 값. (MES 알람코드 A101은 알람 ErrorCode 조건에서만
    걸리고, 재고거래유형 A101 실사 조정(감소)은 표준 값이라 걸리지 않는다 — 2026-12-03)"""
    from .ontology import cards, code_labels, code_sources
    used = {t.lower() for t in re.findall(r'\b(?:ksx|ext)\s*\.\s*"?(\w+)"?', sql, re.I)}
    cs = [c for c in cards(ctx).values() if {t.lower() for t in (c.get("physical") or {})} & used] or list(cards(ctx).values())
    col_groups: dict[str, set] = {}                      # 같은 열 이름도 명사마다 코드 그룹이 다르다(ErrorCode: 설비·서비스·이송)
    for c in cs:
        for x in c.get("codes") or []:
            col_groups.setdefault(x["attr"], set()).add(x["group"])
    pairs = [(m.group(1), m.group(2)) for m in EQ_LIT.finditer(sql)]
    for m in IN_LIT.finditer(sql):
        pairs += [(m.group(1), v) for v in re.findall(r"'([^']*)'", m.group(2))]
    labels, srcs = code_labels(ctx), code_sources(ctx)
    out = []
    for col, v in pairs:
        gs = col_groups.get(col) or set()
        if not gs or any(v in (labels.get(g) or {}) for g in gs):
            continue
        for g, std, lst in [(g, std, lst) for g in sorted(gs) for std, lst in (srcs.get(g) or {}).items()]:
            for sy, gr, code, nm in lst:
                if code == v and std != v:
                    lab = (labels.get(g) or {}).get(std, "")
                    out.append(f"\"{col}\" = '{v}'은 원천 코드({sy} {gr} {v}{' ' + nm if nm else ''}) — 원장 값은 '{std}'{' ' + lab if lab else ''}")
    return sorted(set(out))


def table_schemas(bare: str) -> set[str]:
    """FROM·JOIN 뒤 테이블의 스키마 이름. 함수 안의 FROM(EXTRACT(EPOCH FROM r."RunTime") · SUBSTRING(x FROM 2) · TRIM(… FROM x))은
    테이블 참조가 아니다 — 3회차 Q-SC02-05: 별칭 r을 스키마로 보고 거절(scope_denied ['r'])."""
    nofn = re.sub(r'\b(extract|substring|trim|overlay)\s*\(([^()]*?)\bfrom\b', r'\1(\2,', bare, flags=re.I)
    # 결정 #94: 'IS [NOT] DISTINCT FROM 별칭.열'의 FROM도 테이블 참조가 아니다 — 12-17 Claude D-SC02-14 별칭 p·po를 스키마로 보고 거절
    nofn = re.sub(r'\bdistinct\s+from\b', 'distinct_from', nofn, flags=re.I)
    return {m.group(1).lower() for m in re.finditer(r'\b(?:from|join)\s+"?([A-Za-z_]\w*)"?\s*\.', nofn, re.I)}


def check_sql(ctx: Context, sql: str) -> str:
    """검증 4종(12.4) — 구문(PostgreSQL 파서, EXPLAIN)·어휘(카탈로그, 유사 이름 제안)·안전(SELECT 하나)·권한(ksx·ext만).
    통과하면 정리된 SQL. 권한(행 범위)은 실행 때 RLS가 강제한다."""
    s = sql.strip().rstrip(";").strip()
    ctx.cache["ident_fixes"] = []
    try:
        s, ctx.cache["ident_fixes"] = resolve_idents(s, catalog(ctx))
    except Exception:  # noqa: BLE001 — 카탈로그를 못 읽으면 보정 없이(아래 검사·EXPLAIN이 판단)
        pass
    bare = _strip(s)
    if ";" in bare:
        raise ToolError("invalid_args", "SQL은 한 문장만")
    if not re.match(r"^\s*(\(?\s*select|with)\b", bare, re.I):
        if WRITE.match(bare.strip()):
            raise ToolError("write_denied", "읽기 전용 — SELECT(WITH … SELECT)만 허용")
        raise ToolError("invalid_args", "SELECT(WITH … SELECT)만 허용")
    if DML.search(bare):
        raise ToolError("write_denied", "읽기 전용 — 쓰기 구문 포함")
    if DANGER.search(bare):
        raise ToolError("scope_denied", "허용되지 않은 함수(세션·파일·외부 접속) — 범위 세션 변수는 도구가 정한다")
    schemas = {m.group(2).lower() for m in SCHEMA_REF.finditer(bare)}
    tables = table_schemas(bare)
    bad = sorted((tables | {x for x in schemas if x in {"stg", "xfm", "audit", "pg_catalog", "information_schema", "public",
                                                         "ag_catalog", "pgsync", "ksx_graph"}}) - ALLOWED_SCHEMAS)
    if bad:
        src = [b for b in bad if b in ("erp", "mes", "qms", "stg", "xfm", "audit")]
        raise ToolError("scope_denied", f"허용되지 않은 스키마 {bad} — 원장(ksx·ext)만 조회한다"
                        + (" · 원천 시스템과 원장의 차이(ERP에 없는 오더·고아 참조·이상값 격리)는 get_cleansing_history, "
                           "원천 코드 ↔ 표준 코드 대응표는 get_noun_card로 본다" if src else ""))   # 2회차 Q-SC02-13: erp 직접 조회 거절 뒤 포기
    try:
        srcs = source_code_literals(ctx, re.sub(r"--[^\n]*", " ", s))
    except Exception:  # noqa: BLE001 — 코드 대응을 못 읽으면 이 검사는 건너뛴다
        srcs = []
    if srcs:
        raise ToolError("invalid_args", "SQL 조건에 원천 코드 — 원장 표준 코드로 바꿔 다시 부른다: " + "; ".join(srcs[:5]))
    try:
        ledger_rows(ctx, f"select 1 from (select 1) __x where false", extra=f"explain {s};\n")
    except DbError as e:
        err = db_error(e)
        if err.code == "invalid_args":
            err.detail["suggest"] = suggest(ctx, str(e))
            cols = table_columns(ctx, s)
            if cols:
                err.detail["columns"] = cols         # 쓴 테이블의 실제 열 — 열 이름을 지어내지 않게
            err.detail["hint"] = '원장 식별자는 PascalCase + 큰따옴표: SELECT "LotID" FROM ksx."Lot"'
            joins = ext_join_keys(cols)
            if joins:
                # 7회차 Q-SC04-06·14·18: EquipmentStateExt를 SequenceNo로 잇다 형 불일치·없는 열로 5번씩 실패
                err.detail["hint"] += ". 확장 표는 같은 이름의 ID로 잇는다(SequenceNo가 아님): " + "; ".join(joins)
            if "interval" in str(e):
                # 4회차 Q-SC02-05: RunTime(interval)과 분(numeric)을 빼다 4번 실패 — 기간 열은 초로 바꿔 계산
                err.detail["hint"] += ('. 기간(interval) 열(RoutingLine.RunTime·SetupTime·MoveTime 등)은 수와 바로 계산할 수 없다 — '
                                       'EXTRACT(EPOCH FROM "RunTime")/60 처럼 분(초)으로 바꿔 쓴다')
        raise err
    return s


def suggest(ctx: Context, msg: str) -> list[str]:
    """없는 테이블·컬럼 오류에 비슷한 이름(재생성용)."""
    m = re.search(r'(?:relation|column) "([^"]+)" does not exist', msg)
    if not m:
        return []
    name = m.group(1).split(".")[-1]
    cat = catalog(ctx)
    pool = list(cat) + sorted({c for cs in cat.values() for c in cs})
    out = []
    for x in difflib.get_close_matches(name, pool, n=5, cutoff=0.5):
        if x in cat:
            out.append(x)
            continue
        # 열 이름은 소속 표와 함께 — 1회차 Q-SC04-18: 없다는 열(StateStartDateTime)을 표 없이 제안해 같은 표로 다시 부름(ext 확장 표에 있음)
        owners = [t for t, cs in cat.items() if x in cs]
        out += [f'{t.split(".", 1)[0]}."{t.split(".", 1)[1]}"."{x}"' for t in owners[:2]] or [x]
    return out[:6]


def ext_join_keys(cols: dict) -> list[str]:
    """오류 난 SQL이 쓴 확장 표(ext."XExt")의 잇는 열 — ksx."X"와 "XID"로 잇는다."""
    out = []
    for t, cs in (cols or {}).items():
        m = re.fullmatch(r'ext\."?(\w+)Ext"?', t)
        if m and f"{m.group(1)}ID" in cs:
            n = m.group(1)
            out.append(f'ext."{n}Ext" x JOIN ksx."{n}" b ON x."{n}ID" = b."{n}ID"')
    return out


def table_columns(ctx: Context, sql: str) -> dict:
    """SQL의 FROM·JOIN 테이블 → 실제 열 목록(오류 안내용)."""
    cat = catalog(ctx)
    by = {k.split(".", 1)[-1].lower(): k for k in cat}
    out = {}
    for m in re.finditer(r'\b(?:from|join)\s+(?:"?(\w+)"?\s*\.\s*)?"?(\w+)"?', _strip(sql), re.I):
        k = f"{m.group(1).lower()}.{m.group(2)}" if m.group(1) else None
        full = next((x for x in cat if k and x.lower() == k.lower()), None) or by.get(m.group(2).lower())
        if full:
            sch, t = full.split(".", 1)
            out[f'{sch}."{t}"'] = cat[full][:60]
    return out


def sql_query(ctx: Context, sql: str, limit: int = DEFAULT_LIMIT) -> dict:
    limit = max(1, min(int(limit), MAX_LIMIT))
    s = check_sql(ctx, sql)
    try:
        rows = ledger_rows(ctx, f"select * from ({s}) __q limit {limit + 1}")
    except DbError as e:
        raise db_error(e)
    prov = {"store": "원장(PostgreSQL)", "account": ctx.cfg.reader.user, "sql": s,
            "checks": ["구문", "어휘", "안전(SELECT·LIMIT·30초)", "권한(RLS)"]}
    if ctx.cache.get("ident_fixes"):
        prov["identifiers_fixed"] = ctx.cache["ident_fixes"]     # 이름 해석 계층이 고친 표기(측정용)
    if not rows:
        try:
            vals = filter_values(ctx, s)
        except Exception:  # noqa: BLE001 — 안내일 뿐, 실패해도 결과(0행)는 그대로
            vals = {}
        if vals:
            prov["filter_values"] = vals     # 0행일 때 조건 열의 실제 값(범위 안) — 'H'·'WIP'처럼 코드를 짐작한 경우
        try:
            miss = unmatched_values(ctx, s)
        except Exception:  # noqa: BLE001
            miss = {}
        if miss:
            # 2-2 보강(2026-12-04 컨설턴트 승인): 조건 값이 원장(범위 안)에 없어서 난 0행은 '없음'이 아니다 — 확인하지 못한 것
            prov["unmatched_values"] = miss
            # 결정 #118(D-12): 값 확인은 RLS 범위 안에서 한다 — '원장에 없음'이 아니라 '원장에 없거나 권한 범위 밖'(둘을 가르지 않는다)
            pl = ",".join(ctx.scope.describe().get("plants") or [])
            prov["absence"] = (f"조건 값이 원장에 없거나 사용자 권한 제한({'공장 ' + pl + ' ' if pl else ''}범위 밖): "
                               + ", ".join(f"{c} {', '.join(repr(v) for v in vs)}" for c, vs in miss.items())
                               + " — 이 0행은 '데이터 없음'의 근거가 아니다. filter_values의 실제 값으로 다시 조회하거나 '조건 값을 확인하지 못했다'고 답한다")
        try:
            tabs = table_columns(ctx, s)
        except Exception:  # noqa: BLE001
            tabs = {}
        cl = cleansing_notice(ctx, [t.split(".", 1)[-1].strip('"') for t in tabs])
        if cl:
            prov["cleansing"] = cl["rows"]
            prov["cleansing_note"] = cl["note"]
    return result(rows[:limit], prov, ctx.scope.describe(), len(rows) > limit)


COND = re.compile(r'(?:"?(\w+)"?\s*\.\s*)?"(\w+)"\s*(?:=|<>|!=|\bin\s*\(|\blike\b|\bilike\b)\s*\'', re.I)


def unmatched_values(ctx: Context, sql: str) -> dict:
    """0행 결과의 조건 값(열 = '값', 열 in ('값', …), 열 like '패턴') 중 그 열에 한 번도 없는 값 → {열: [값]}. 조회 계정·RLS로 보므로
    범위 밖 값도 '없음'(사용자에게는 확인할 수 없는 값). 각 값이 있는데 조합이 0행이면 빈 사전 — 그것은 진짜 '없음'."""
    tabs = table_columns(ctx, sql)
    pairs = [(m.group(1), m.group(2)) for m in EQ_LIT.finditer(sql)]
    for m in IN_LIT.finditer(sql):
        pairs += [(m.group(1), v) for v in re.findall(r"'([^']*)'", m.group(2))]
    pairs = [(c, v, "=") for c, v in pairs] + [(m.group(1), m.group(3), m.group(2).lower()) for m in LIKE_LIT.finditer(sql)]
    out: dict = {}
    sc = ctx.scope
    known = {"EnterpriseID": {sc.enterprise}, "SiteID": {sc.site}, "PlantID": set(sc.plants)}
    for col, v, op in pairs[:12]:
        if op == "=" and v in known.get(col, ()):
            continue      # 범위 열(PlantID 등)의 사용자 범위 값은 짐작한 코드가 아니다 — 3회차 Q-SC02-19: P2 행이 없는 표에서 'P2'를 없는 값으로 봄
        tab = next((t for t, cols in tabs.items() if col in cols), None)
        if not tab or v in out.get(col, []):
            continue
        lit = "'" + v.replace("'", "''") + "'"
        try:
            hit = ledger_rows(ctx, f'select 1 as x from {tab} where cast("{col}" as text) {op} {lit} limit 1')
        except DbError:
            continue
        if not hit:
            out.setdefault(col, []).append(v)
    return out


def filter_values(ctx: Context, sql: str, per: int = 25) -> dict:
    """0행 결과의 WHERE 조건 열(문자 값 비교) → 그 열의 실제 값 목록. 조회 계정·RLS로 읽어 범위 밖 값은 나오지 않는다."""
    tabs = table_columns(ctx, sql)
    out = {}
    for m in COND.finditer(sql):
        col = m.group(2)
        for t, cols in tabs.items():
            if col in cols and col not in out:
                got = ledger_rows(ctx, f'select distinct "{col}" as v from {t} where "{col}" is not null order by 1 limit {per + 1}')
                vals = [r["v"] for r in got]
                if vals and all(isinstance(v, str) for v in vals):
                    out[col] = vals[:per] + (["…"] if len(vals) > per else [])
        if len(out) >= 4:
            break
    return out


# ------------------------------------------------------------------ 헤더+라인 구조체
def structs(ctx: Context) -> dict:
    """S4 ksx-ledger 스키마의 get_struct 명사 → (헤더 테이블, 라인 테이블, 연결 키). 키는 원장 FK에서 찾는다."""
    if "structs" in ctx.cache:
        return ctx.cache["structs"]
    schema = json.load(open(ctx.path("ontologies/catalog/tools/ksx-ledger.json"), encoding="utf-8"))
    nouns = next(t for t in schema["tools"] if t["name"] == "get_struct")["inputSchema"]["properties"]["noun"]["enum"]
    cat = catalog(ctx)
    out = {}
    for n in nouns:
        h, l = f"ksx.{n}Header", f"ksx.{n}Line"
        if h in cat and l in cat:
            key = [c for c in cat[h] if c in cat[l] and c.endswith(("ID", "Number")) and c not in ("EnterpriseID", "SiteID", "PlantID")
                   and not c.endswith(("CreatorID", "ModifierID"))]
            out[n] = (h, l, key)
    ctx.cache["structs"] = out
    return out


def _q(t: str) -> str:
    s, n = t.split(".")
    return f'{s}."{n}"'


def get_struct(ctx: Context, noun: str, key: dict) -> dict:
    st = structs(ctx)
    if noun not in st:
        raise ToolError("not_found", f"{noun}: 원장에 헤더·라인 테이블이 없음", available=sorted(st))
    h, l, link = st[noun]
    cat = catalog(ctx)
    if not key or any(k not in cat[h] for k in key):
        raise ToolError("invalid_args", f"key는 {h} 컬럼으로", columns=[c for c in cat[h] if c.endswith(("ID", "Number"))])
    cond = " and ".join(f'h."{k}" = \'{str(v).replace(chr(39), chr(39) * 2)}\'' for k, v in key.items())
    on = " and ".join(f'l."{k}" = h."{k}"' for k in link)
    hcols = [c for c in cat[h] if not c.endswith("SequenceNo")]
    lcols = [c for c in cat[l] if c not in hcols and not c.endswith("SequenceNo")]
    sel = ", ".join([f'h."{c}"' for c in hcols] + [f'l."{c}"' for c in lcols])
    order = ", ".join(f'l."{c}"' for c in cat[l] if c.endswith("Sequence")) or "1"
    sql = f"select {sel} from {_q(h)} h left join {_q(l)} l on {on} where {cond} order by {order}"
    try:
        rows = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    return result(rows, {"store": "원장(PostgreSQL)", "header": h, "line": l, "join": link, "key": key,
                         "uk": [f"{h.split('.')[1]}:{'|'.join(str(v) for v in key.values())}"]},
                  ctx.scope.describe(), False)


def get_bom_tree(ctx: Context, itemID: str, depth: int = 10) -> dict:
    depth = max(1, min(int(depth), 20))
    item = itemID.replace("'", "''")
    now = ctx.sql_now()
    sql = f"""
with recursive x(parent, child, qty, lvl, path) as (
  select l."BOMID", l."ChildItemID", l."ActualRequirementQuantity"::numeric, 1, array[l."BOMID"::text, l."ChildItemID"::text]
  from ksx."BOMLine" l
  where l."BOMID" = '{item}' and l."ValidStartDateTime" <= {now} and coalesce(l."ValidEndDateTime", {now}) >= {now}
  union all
  select l."BOMID", l."ChildItemID", l."ActualRequirementQuantity"::numeric, x.lvl + 1, x.path || l."ChildItemID"::text
  from x join ksx."BOMLine" l on l."BOMID" = x.child
  where x.lvl < {depth} and not l."ChildItemID" = any(x.path)
    and l."ValidStartDateTime" <= {now} and coalesce(l."ValidEndDateTime", {now}) >= {now})
select parent, child, qty, lvl from x order by lvl, parent, child"""
    try:
        rows = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    return result(rows, {"store": "원장(PostgreSQL)", "table": "ksx.BOMLine", "as_of": ctx.as_of or "now",
                         "uk": [f"BOMLine:{r['parent']}|{r['child']}" for r in rows[:50]]},
                  ctx.scope.describe(), False)


# ------------------------------------------------------------------ S3 정제 기록(D-9)
def _camel(k: str) -> str:
    m = re.match(r"^([A-Z]+)(?=[A-Z][a-z]|$)", k)
    if m and len(m.group(1)) > 1:
        return m.group(1).lower() + k[len(m.group(1)):]
    return k[:1].lower() + k[1:]


def rule_notes(ctx: Context) -> dict:
    """S3 정제 규칙(s3_plan.yaml rules) → {규칙 ID: {이슈, 처리, 명사, 판단, 결정 사유}}. 같은 이슈의 첫 규칙 note가 결정 사유."""
    if "rule_notes" not in ctx.cache:
        plan = yaml_load(ctx.path(ctx.mcp.get("s3_plan", f"mapping/{ctx.cfg.ent.lower()}/s3_plan.yaml")))
        rules = plan.get("rules") or []
        first = {}
        for r in rules:
            first.setdefault(r.get("issue"), r.get("note", ""))
        ctx.cache["rule_notes"] = {r["id"]: {"issue": r.get("issue"), "action": r.get("action"), "model": r.get("model"),
                                             "note": r.get("note", ""), "decision": first.get(r.get("issue"), "")}
                                   for r in rules}
    return ctx.cache["rule_notes"]


def get_cleansing_history(ctx: Context, noun: str | None = None, rule: str | None = None, lotID: str | None = None,
                          limit: int = DEFAULT_LIMIT) -> dict:
    if not (noun or rule or lotID):
        raise ToolError("invalid_args", "noun·rule·lotID 중 하나 이상")
    notes = rule_notes(ctx)
    if rule and rule not in notes:
        raise ToolError("not_found", f"정제 규칙 {rule} 없음", available=sorted(notes))
    def for_noun(n):
        from .ground import mask_scope
        return {r: mask_scope(ctx, v["note"][:120])[0] for r, v in notes.items() if str(v.get("model") or "").split("_")[0] == n}
    if noun and rule and str(notes[rule].get("model") or "").split("_")[0] != noun:
        # 3회차 Q-SC02-13: Lot에 R08b(완공 시각 보정, OperationEnd)를 골라 0행 → "없음". 규칙과 명사가 어긋나면 그 명사의 규칙을 알린다
        raise ToolError("invalid_args", f"정제 규칙 {rule}은(는) {notes[rule].get('model')} 대상 — {noun}의 규칙으로 다시(또는 rule 없이 noun만)",
                        rules_for_noun=for_noun(noun))
    cond = []
    if noun:
        cond.append(f"split_part(model, '_', 1) = '{noun.replace(chr(39), '')}'")
    if rule:
        cond.append(f"rule_id = '{rule}'")
    if lotID:
        cond.append(f"row_data->>'LotID' = '{lotID.replace(chr(39), chr(39) * 2)}'")
    limit = max(1, min(int(limit), MAX_LIMIT))
    sql = ("select rule_id, issue_id, action, model, row_data, to_char(logged_at, 'YYYY-MM-DD HH24:MI:SS') as logged_at, run_id "
           f"from audit.cleansing_history where {' and '.join(cond)} order by rule_id, q_id limit {limit + 1}")
    try:
        raw = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    from .ground import mask_scope
    rows = []
    for r in raw[:limit]:
        n = notes.get(r["rule_id"], {})
        note, decision = mask_scope(ctx, n.get("note", ""), n.get("decision", ""))   # 결정 #147: 사람이 쓴 글의 범위 밖 ID 가림
        row = {"rule_id": r["rule_id"], "issue_id": r["issue_id"], "action": r["action"], "noun": r["model"].split("_")[0],
               "model": r["model"], "processed_at": r["logged_at"], "note": note, "decision": decision}
        for k, v in (r["row_data"] or {}).items():
            if k not in ("EnterpriseID", "SiteID") and v is not None:
                row.setdefault(_camel(k), v)
        rows.append(row)
    return result(rows, {"store": "원장 audit.cleansing_history(S3 정제 기록, 마지막 게시)", "run_id": raw[0]["run_id"] if raw else None,
                         "rules": f"mapping/{ctx.cfg.ent.lower()}/s3_plan.yaml", "review": f"mapping/{ctx.cfg.ent.lower()}/S3_정제규칙_검토서_{ctx.cfg.ent}.xlsx",
                         "meaning": "원장에는 보정된 값이 있다 — 여기의 값은 원천 행(보정 전)",
                         **({"rules_for_noun": for_noun(noun)} if noun and not raw else {})},
                  ctx.scope.describe(), len(raw) > limit)



def _day(v, name):
    if v is None:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
        raise ToolError("invalid_args", f"{name}는 YYYY-MM-DD")
    return f"(date '{v}' + 1)" if name == "to" else f"date '{v}'"   # 끝일은 그날 포함(⑥ 2026-12-14, v1.7)


def production_output(ctx: Context, itemID: str | None = None, **kw) -> dict:
    """생산량 — MES 마지막 공정 완공 양품(현장관리용)과 ERP 생산입고(재고·원가 확정용, MES 실적 인터페이스)를 함께
    (2026-12-03 컨설턴트 결정 (나), 2026-12-04 역할 보완).
    마지막 공정은 라우팅의 마지막 공정 표시(RoutingLine.LastOperationIndicator) — EWP는 포장(최종검사 뒤 양품을 포장).
    MES 마지막 공정 실적과 ERP 생산 실적은 맞아야 하므로, 다르면 그 차이를 안내한다. 창고 입고 시기는 다를 수 있어 ERP 입고를 기준으로 삼지 않는다."""
    f, t = _day(kw.get("from"), "from"), _day(kw.get("to"), "to")
    lit = "'" + str(itemID or "").replace("'", "''") + "'"
    it = f' and k."ItemID" = {lit}' if itemID else ""
    ie = f' and r."ItemID" = {lit}' if itemID else ""
    sql = f"""
with last as (
  select distinct h."ItemID", l."OperationID"
  from ksx."RoutingHeader" h join ksx."RoutingLine" l on l."RoutingID" = h."RoutingID"
  where lower(cast(l."LastOperationIndicator" as text)) in ('true', 't', 'y', '1')),
mes as (
  select k."ItemID", min(o."OperationID") as op, sum(o."ProducedQuantity" - coalesce(o."DefectQuantity", 0)) as q, count(*) as n
  from ksx."OperationEnd" o join ksx."Lot" k on k."LotID" = o."LotID"
  join last on last."ItemID" = k."ItemID" and last."OperationID" = o."OperationID"
  where true{it}{f" and o.{chr(34)}OperationEndTime{chr(34)} >= {f}" if f else ""}{f" and o.{chr(34)}OperationEndTime{chr(34)} < {t}" if t else ""}
  group by 1),
erp as (
  select r."ItemID", sum(r."ItemUnitQuantity") as q, count(*) as n,
         sum(r."ItemUnitQuantity") filter (where x."ProductIncomingOriginType" = 'MES') as q_mes,
         sum(r."ItemUnitQuantity") filter (where x."ProductIncomingOriginType" = 'MANUAL') as q_man,
         count(*) filter (where x."ProductIncomingOriginType" = 'MANUAL') as n_man,
         sum(r."ItemUnitQuantity") filter (where x."ProductIncomingOriginType" = 'LEGACY') as q_leg,
         sum(r."ItemUnitQuantity") filter (where x."ProductIncomingOriginType" is null) as q_unk
  from ksx."ProductIncoming" r
  left join ext."ProductIncomingExt" x on x."EnterpriseID" = r."EnterpriseID" and x."ProductIncomingID" = r."ProductIncomingID"
       and x."ProductIncomingSequence" = r."ProductIncomingSequence"
  where true{ie}{f" and r.{chr(34)}InventoryTransactionDate{chr(34)} >= {f}" if f else ""}{f" and r.{chr(34)}InventoryTransactionDate{chr(34)} < {t}" if t else ""}
  group by 1)
select coalesce(m."ItemID", e."ItemID") as "ItemID", m.op as "마지막공정", m.q as "MES_완공양품", m.n as "MES_완공건수",
       e.q as "ERP_생산입고", e.n as "ERP_입고건수", e.q_mes as "ERP_MES연계", e.q_man as "ERP_수기입고_예외", e.n_man as "ERP_수기건수",
       e.q_leg as "ERP_도입전이력", e.q_unk as "ERP_출처없음",
       coalesce(m.q, 0) - coalesce(e.q_mes, 0) as "차이"
from mes m full join erp e on e."ItemID" = m."ItemID" order by 1"""
    try:
        rows = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    for r in rows:
        notes = []
        d = r.get("차이") or 0
        if d:
            notes.append(f"MES 마지막 공정 실적(현장)과 ERP 생산입고 중 MES 연계분이 {d:+,.0f} 다름 — 두 실적은 맞아야 하므로 인터페이스 반영(입고 시점·누락)을 확인")
        if r.get("ERP_수기입고_예외"):
            notes.append(f"ERP 수기 입력(예외) {r.get('ERP_수기건수') or 0}건 {r['ERP_수기입고_예외']:,.0f}개 — MES 실적 없이 ERP에 직접 등록한 예외처리, "
                         "재고·원가(ERP 생산입고 전체)에는 들어가고 MES 실적과는 대조하지 않음")
        if r.get("ERP_도입전이력"):
            notes.append(f"MES 도입 전 이력 {r['ERP_도입전이력']:,.0f}개 — 같은 기간 MES 실적이 없어 대조하지 않음")
        if r.get("ERP_출처없음"):
            notes.append(f"출처 구분이 없는 ERP 생산입고 {r['ERP_출처없음']:,.0f}개")
        r["안내"] = " / ".join(notes) or None
    prov = {"store": "원장 OperationEnd(마지막 공정) + ProductIncoming",
            "views": {"MES 공정실적(현장관리용)": "MES 마지막 공정 완공 양품수량 = 생산수량 − 불량수량(OperationEnd ← mes.tb_trk_out good_qty) — 마지막 공정은 라우팅 RoutingLine.LastOperationIndicator. ERP 생산입고는 양품만 집계하므로 양품수량끼리 대조(결정 #48)",
                      "ERP 생산입고(재고·원가 확정용)": "ProductIncoming ← erp.tb_pp_rcpt(생산입고, MES 실적 인터페이스) — 전체가 재고·원가 확정 수량",
                      "ERP 출처(ProductIncomingExt.ProductIncomingOriginType ← src)": "MES 연계(MES 실적과 대조) · 수기 입력(예외, 대조 제외·안내) · MES 도입 전 이력(대조 제외)"},
            "rule": "컨설턴트 결정: 생산 수량은 용도로 기준을 고른다 — 현장 생산량은 MES 마지막 공정 실적, 재고·원가 확정은 ERP 생산입고(2026-12-04). 용도가 드러나지 않으면 MES 기본·ERP 한 줄(2026-12-03 (나)). 둘은 맞아야 하며 다르면 안내. 대조는 ERP의 MES 연계분과 — 수기 입력은 예외처리로 따로 안내(2026-12-04)",
            "item": itemID, "from": kw.get("from"), "to": kw.get("to")}
    return result(rows, prov, ctx.scope.describe(), False)

def lot_quantity(ctx: Context, lotID: str | None = None, itemID: str | None = None, **kw) -> dict:
    """LOT 수량 — 현장은 생산수량·양품수량·불량수량을 구분한다(2026-12-07 컨설턴트 결정 #48, 표준 KS X 9101 정의):
    생산수량(ProducedQuantity) = 양품 + 불량(전체), 불량수량(DefectQuantity), 양품수량 = 생산수량 − 불량수량,
    양품 잔량 = 양품수량 − 출고수량. MES LOT은 공정 실적으로만 갱신돼 출고가 빠지지 않는다 —
    출고수량은 ERP 출고(ProductRelease ← erp.tb_sd_dlv), 재고는 ERP LOT 재고(LotInventory ← erp.tb_mm_stock_lot)가 기준."""
    if not lotID and not itemID:
        raise ToolError("invalid_args", "lotID 또는 itemID 중 하나는 필요")
    need_value(ctx, 'ksx."Lot"', "LotID", lotID, "LOT ID")
    need_value(ctx, 'ksx."ItemMaster"', "ItemID", itemID if not lotID else None, "품목 ID")
    lit = lambda v: "'" + str(v).replace("'", "''") + "'"
    w = f'k."LotID" = {lit(lotID)}' if lotID else f'k."ItemID" = {lit(itemID)}'
    sql = f"""
with rel as (
  select "LotID",
         sum("SalesQuantity") filter (where not coalesce("ReturnIndicator", false)) as q_out,
         count(*) filter (where not coalesce("ReturnIndicator", false)) as n_out,
         sum("SalesQuantity") filter (where coalesce("ReturnIndicator", false)) as q_rtn
  from ksx."ProductRelease" group by 1),
inv as (select "LotID", sum("InventoryQuantity") as q, string_agg(distinct "WarehouseID", ',') as wh from ext."LotInventory" group by 1)
select k."LotID", k."ItemID", k."LotState" as "상태", k."CurrentOperationID" as "현재공정",
       k."LotCreatedQuantity" as "생성수량", k."ProducedQuantity" as "생산수량", k."DefectQuantity" as "불량수량",
       k."ProducedQuantity" - coalesce(k."DefectQuantity", 0) as "양품수량",
       coalesce(r.q_out, 0) as "출고수량", r.n_out as "출고건수", r.q_rtn as "반품수량",
       k."ProducedQuantity" - coalesce(k."DefectQuantity", 0) - coalesce(r.q_out, 0) + coalesce(r.q_rtn, 0) as "양품잔량",
       i.q as "ERP_LOT재고", i.wh as "ERP_창고"
from ksx."Lot" k left join rel r on r."LotID" = k."LotID" left join inv i on i."LotID" = k."LotID"
where {w} order by 1"""
    try:
        rows = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    for r in rows:
        notes = []
        made, prod = r.get("생성수량"), r.get("생산수량")
        if prod is None:
            notes.append("생산수량이 비어 있어 양품수량 = 생산수량 − 불량수량을 확인할 수 없음")
        elif made is not None and float(made) != float(prod):
            notes.append(f"생성수량({float(made):,.0f})과 생산수량(양품 + 불량, {float(prod):,.0f})이 다름 — 진행 중이거나 기록 확인 필요")
        rem, inv = r.get("양품잔량"), r.get("ERP_LOT재고")
        if inv is not None and rem is not None and float(rem) != float(inv):
            notes.append(f"양품 잔량({float(rem):,.0f})과 ERP LOT 재고({float(inv):,.0f})가 {float(rem) - float(inv):+,.0f} 다름 — "
                         "재고는 ERP가 기준, 출고 외 이동(폐기·이관·조정)이나 반영 누락을 확인")
        r["안내"] = " / ".join(notes) or None
    prov = {"store": "원장 Lot + ProductRelease + LotInventory",
            "views": {"생산수량·불량수량·양품수량(MES, 현장)": "생산수량 Lot.ProducedQuantity ← mes.tb_lot cur_qty + ng_qty(양품 + 불량), 불량수량 ← ng_qty, 양품수량 = 생산수량 − 불량수량(= cur_qty), 출고 미반영",
                      "출고수량(ERP)": "ProductRelease.SalesQuantity ← erp.tb_sd_dlv(반품 제외, 반품은 되돌림)",
                      "재고(ERP, 재고·원가 확정)": "LotInventory.InventoryQuantity ← erp.tb_mm_stock_lot(현재고 LOT별)"},
            "rule": "컨설턴트 정의(2026-12-07 결정 #48): 생산수량 = 양품 + 불량, 양품수량 = 생산수량 − 불량수량, 양품 잔량 = 양품수량 − 출고수량. 재고를 물으면 ERP LOT 재고가 기준",
            "lot": lotID, "item": itemID}
    return result(rows, prov, ctx.scope.describe(), False)


def order_progress(ctx: Context, productionOrderID: str | None = None, itemID: str | None = None, late_start_only: bool = False,
                   limit: int = 100, **kw) -> dict:
    """생산지시(제조오더) 진행 묶음(결정 #148, S9 ⑧) — 오더마다 계획(시작·종료·완료기한·지시수량)과 실적(LOT별 현재 공정·상태·보류,
    생산·불량·양품, 첫 착공·마지막 완공)을 한 번에. 착공·완공 기록에는 오더 열이 없어 LOT(Lot.ProductionOrderID)로 잇는다 —
    모델이 이 연결을 SQL 시행착오로 찾던 4~8단계(Q-SC02-02·Q-SC02-19)를 한 단계로. 표준 명사(KS X 9101)만 쓴다(원칙 G1).
    from·to: 계획 시작일 범위(YYYY-MM-DD). late_start_only: 첫 착공일이 계획 시작일보다 늦은 오더만."""
    f, t = _day(kw.get("from"), "from"), _day(kw.get("to"), "to")
    lit = lambda v: "'" + str(v).replace("'", "''") + "'"  # noqa: E731
    if productionOrderID:
        need_value(ctx, 'ksx."ProductionOrder"', "ProductionOrderID", productionOrderID, "생산지시 ID")
    w = []
    if productionOrderID:
        w.append(f'p."ProductionOrderID" = {lit(productionOrderID)}')
    if itemID:
        w.append(f'p."ItemID" = {lit(itemID)}')
    if f:
        w.append(f'p."ScheduleStartDateTime" >= {f}')
    if t:
        w.append(f'p."ScheduleStartDateTime" < {t}')
    limit = max(1, min(int(limit), MAX_LIMIT))
    sql = f"""
with st as (select "LotID", min("OperationStartTime") as first_start, count(*) as n_start from ksx."OperationStart" group by 1),
en as (select "LotID", max("OperationEndTime") as last_end from ksx."OperationEnd" group by 1),
lots as (
  select k."ProductionOrderID", coalesce(k."ProductionOrderSequence", 1) as seq, k."LotID", k."ItemID", k."PlantID", k."LotState",
         k."CurrentOperationID", k."NextOperationID", k."HoldIndicator", k."ProducedQuantity", k."DefectQuantity",
         st.first_start, en.last_end
  from ksx."Lot" k left join st on st."LotID" = k."LotID" left join en on en."LotID" = k."LotID"
  where k."ProductionOrderID" is not null),
o as (
  select p."ProductionOrderID", p."ProductionOrderSequence", p."ItemID", p."PlantID", p."ProductionOrderQuantity" as "지시수량",
         to_char(p."ScheduleStartDateTime", 'YYYY-MM-DD HH24:MI') as "계획시작", to_char(p."ScheduleEndDateTime", 'YYYY-MM-DD HH24:MI') as "계획종료",
         to_char(p."ProductionDueDateTime", 'YYYY-MM-DD HH24:MI') as "완료기한",
         count(l."LotID") as "LOT수",
         sum(l."ProducedQuantity") as "생산수량", sum(l."DefectQuantity") as "불량수량",
         sum(l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) as "양품수량",
         to_char(min(l.first_start), 'YYYY-MM-DD HH24:MI') as "첫착공", to_char(max(l.last_end), 'YYYY-MM-DD HH24:MI') as "마지막완공",
         case when min(l.first_start) is null then null
              else min(l.first_start)::date - p."ScheduleStartDateTime"::date end as "착공_계획대비_일",
         json_agg(json_build_object('LotID', l."LotID", 'ItemID', l."ItemID", 'PlantID', l."PlantID", '상태', l."LotState",
                  '현재공정', l."CurrentOperationID", '다음공정', l."NextOperationID", '보류', l."HoldIndicator",
                  '생산수량', l."ProducedQuantity", '불량수량', l."DefectQuantity",
                  '양품수량', l."ProducedQuantity" - coalesce(l."DefectQuantity", 0),
                  '첫착공', to_char(l.first_start, 'YYYY-MM-DD HH24:MI'), '마지막완공', to_char(l.last_end, 'YYYY-MM-DD HH24:MI'))
                  order by l."LotID") filter (where l."LotID" is not null) as "LOT"
  from ksx."ProductionOrder" p
  left join lots l on l."ProductionOrderID" = p."ProductionOrderID" and l.seq = coalesce(p."ProductionOrderSequence", 1)
  where {' and '.join(w) or 'true'}
  group by p."ProductionOrderID", p."ProductionOrderSequence", p."ItemID", p."PlantID", p."ProductionOrderQuantity",
           p."ScheduleStartDateTime", p."ScheduleEndDateTime", p."ProductionDueDateTime")
select * from o {'where "착공_계획대비_일" > 0' if late_start_only else ''} order by "계획시작", "ProductionOrderID" limit {limit + 1}"""
    try:
        rows = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    rows, trunc = rows[:limit], len(rows) > limit
    with_lot = [r for r in rows if r.get("LOT수")]
    late = [r for r in with_lot if (r.get("착공_계획대비_일") or 0) > 0]
    summary = {"오더수": len(rows), "LOT가_있는_오더": len(with_lot), "LOT가_없는_오더": len(rows) - len(with_lot),
               "착공이_계획보다_늦은_오더": len(late), "범위_전체": not (productionOrderID or itemID or f or t)}
    prov = {"store": "원장 ProductionOrder + Lot + OperationStart·OperationEnd(LOT으로 연결)",
            "join": "착공·완공 기록에는 생산지시 열이 없다 — Lot.ProductionOrderID(·Sequence)로 오더에 잇는다. 오더에 연결된 LOT이 없으면 실적 없음",
            "rule": "양품수량 = 생산수량 − 불량수량(결정 #48). 착공_계획대비_일 = 첫 착공일 − 계획 시작일(양수면 늦게 시작, 음수면 먼저 시작)",
            "summary": summary, "order": productionOrderID, "item": itemID, "late_start_only": bool(late_start_only)}
    return result(rows, prov, ctx.scope.describe(), trunc)


def defect_breakdown(ctx: Context, operationID: str | None = None, itemID: str | None = None, lotID: str | None = None,
                     **kw) -> dict:
    """불량 — 공정별 총계는 완공 불량(OperationEnd.DefectQuantity ← tb_trk_out.ng_qty), 유형별은 불량코드 유형별 기록
    (ProductionPerformanceQuality ← tb_qc_defect). 유형 기록이 총계보다 적으면 그 나머지를 '유형 미상'으로(2026-12-04 컨설턴트 결정).
    두 기록은 같은 완공(trk_out_id)으로 잇는다: OperationEndID 'TO-n' ↔ ProductionPerformanceID 'PP-n'."""
    f, t = _day(kw.get("from"), "from"), _day(kw.get("to"), "to")
    lit = lambda v: "'" + str(v).replace("'", "''") + "'"
    w = []
    if operationID:
        w.append(f'o."OperationID" = {lit(operationID)}')
    if itemID:
        w.append(f'k."ItemID" = {lit(itemID)}')
    if lotID:
        w.append(f'o."LotID" = {lit(lotID)}')
    if f:
        w.append(f'o."OperationEndTime" >= {f}')
    if t:
        w.append(f'o."OperationEndTime" < {t}')
    sql = f"""
with oe as (
  select o."OperationEndID", o."OperationID", o."DefectQuantity"
  from ksx."OperationEnd" o join ksx."Lot" k on k."LotID" = o."LotID"
  where {" and ".join(w) or "true"}),
tot as (select "OperationID", sum("DefectQuantity") as q, count(*) as n from oe group by 1),
typ as (
  select oe."OperationID", p."DefectTypeCode", p."DefectTypeDetailCode", sum(p."DefectTypeQuantity") as q
  from oe join ksx."ProductionPerformanceQuality" p on p."ProductionPerformanceID" = 'PP-' || substr(oe."OperationEndID", 4)
  group by 1, 2, 3)
select t."OperationID" as "공정", t.q as "공정_완공불량", y."DefectTypeCode" as "불량유형", y."DefectTypeDetailCode" as "불량코드",
       y.q as "수량"
from tot t left join typ y on y."OperationID" = t."OperationID"
order by 1, y.q desc nulls last"""
    try:
        raw = ledger_rows(ctx, sql)
    except DbError as e:
        raise db_error(e)
    from .ontology import code_labels
    names = code_labels(ctx)
    rows, by_op = [], {}
    for r in raw:
        by_op.setdefault(r["공정"], {"tot": r["공정_완공불량"], "types": []})
        if r.get("불량코드") is not None:
            by_op[r["공정"]]["types"].append(r)
    for op, d in by_op.items():
        tot = float(d["tot"] or 0)
        typed = sum(float(x["수량"] or 0) for x in d["types"])
        for x in d["types"]:
            rows.append({"공정": op, "공정_완공불량": d["tot"], "불량유형": x["불량유형"],
                         "불량유형명": (names.get("DefectTypeCode") or {}).get(x["불량유형"]),
                         "불량코드": x["불량코드"], "불량코드명": (names.get("DefectTypeDetailCode") or {}).get(x["불량코드"]),
                         "수량": x["수량"]})
        if tot - typed > 0:
            rows.append({"공정": op, "공정_완공불량": d["tot"], "불량유형": None, "불량유형명": "유형 미상", "불량코드": None,
                         "불량코드명": "유형 미상", "수량": tot - typed,
                         "안내": f"{op} 완공 불량 {tot:,.0f}개 중 {tot - typed:,.0f}개는 불량코드 유형 기록이 없음(유형 미상)"})
        elif typed > tot:
            rows.append({"공정": op, "공정_완공불량": d["tot"], "불량유형": None, "불량유형명": None, "불량코드": None,
                         "불량코드명": None, "수량": None,
                         "안내": f"{op} 유형별 합 {typed:,.0f}개가 완공 불량 {tot:,.0f}개보다 많음 — 기록 확인 필요"})
    prov = {"store": "원장 OperationEnd(완공 불량) + ProductionPerformanceQuality(불량코드 유형별)",
            "views": {"총계": "OperationEnd.DefectQuantity ← mes.tb_trk_out.ng_qty(완공 불량)",
                      "유형별": "ProductionPerformanceQuality.DefectTypeQuantity ← mes.tb_qc_defect(불량코드별), 같은 완공(trk_out_id)으로 연결"},
            "rule": "2026-12-04 컨설턴트 결정: 불량 수량 총계는 완공 불량, 유형별은 불량코드 유형별 기록 — 기록이 없는 나머지는 '유형 미상'으로 안내",
            "operation": operationID, "item": itemID, "lot": lotID, "from": kw.get("from"), "to": kw.get("to")}
    return result(rows, prov, ctx.scope.describe(), False)


def need_value(ctx: Context, table: str, col: str, value, label: str):
    """ID 인자가 원장(범위 안)에 있는지 — 없으면 0행 대신 not_found(+ 비슷한 값). 1회차 Q-SC02-18: lot_yield(lotID="200EA")가
    0행을 돌려줘 "데이터가 없습니다"로 답함(LOT 크기를 ID로 넣음)."""
    if value in (None, ""):
        return
    v = str(value).replace("'", "''")
    try:
        if ledger_rows(ctx, f'select 1 as x from {table} where "{col}" = \'{v}\' limit 1'):
            return
        near = [r["v"] for r in ledger_rows(ctx, f'select distinct "{col}" as v from {table} where "{col}" ilike \'%{v[:4]}%\' order by 1 limit 5')]
    except DbError:
        return                                             # 확인하지 못하면 원래 동작(조회)대로
    raise ToolError("not_found", f"{label} '{value}'은(는) 원장(사용자 범위)에 없음 — {label} 값으로 다시(수량·크기는 ID가 아니다)",
                    suggest=near)


def lot_yield(ctx: Context, lotID: str | None = None, itemID: str | None = None, **kw) -> dict:
    """LOT 추적 수율(2026-12-04 컨설턴트 승인) — 투입 LOT(하우징)을 계보로 완제품 LOT까지 따라가 최종 공정 양품 ÷ 첫 공정 투입.
    계보: 생산실적투입품목(ProductionPerformanceItem.LotID = 투입 LOT) ↔ 생산실적(ProductionPerformance.LotID = 완제품 LOT).
    투입 = 투입 LOT 첫 착공(OperationStart.LotCreatedQuantity, 주조 P100), 최종 = 완제품 라우팅 마지막 공정(LastOperationIndicator,
    포장 A400) 완공 양품. 공정 양품율·직행률(FPY)은 KPI PR03(get_kpi) — 이것은 같은 LOT을 끝까지 따라간 실적치.
    기간(from·to)은 최종 공정 완공일."""
    f, t = _day(kw.get("from"), "from"), _day(kw.get("to"), "to")
    need_value(ctx, 'ksx."Lot"', "LotID", lotID, "LOT ID")
    need_value(ctx, 'ksx."ItemMaster"', "ItemID", itemID, "품목 ID")
    lit = lambda v: "'" + str(v).replace("'", "''") + "'"
    w = []
    if lotID:
        w.append(f'(i."LotID" = {lit(lotID)} or pp."LotID" = {lit(lotID)})')
    if itemID:
        w.append(f'(h."ItemID" = {lit(itemID)} or fg."ItemID" = {lit(itemID)})')
    link_sql = f"""
select distinct i."LotID" as hsg, h."ItemID" as hsg_item, pp."LotID" as fg, fg."ItemID" as fg_item, i."IssuedQuantity" as issued
from ksx."ProductionPerformanceItem" i
join ksx."ProductionPerformance" pp using ("ProductionPerformanceID", "ProductionPerformanceSequence")
join ksx."Lot" h on h."LotID" = i."LotID" join ksx."Lot" fg on fg."LotID" = pp."LotID"
where exists (select 1 from ksx."OperationStart" s where s."LotID" = i."LotID"){"".join(" and " + x for x in w)}
order by 3 limit 500"""
    try:
        links = ledger_rows(ctx, link_sql)
        lots = sorted({r["hsg"] for r in links} | {r["fg"] for r in links})
        items = sorted({r["hsg_item"] for r in links} | {r["fg_item"] for r in links})
        if not lots:
            ops, starts, route = [], [], []
        else:
            inl = ", ".join(lit(x) for x in lots)
            ops = ledger_rows(ctx, f'select "LotID", "OperationID", sum("ProducedQuantity" - coalesce("DefectQuantity", 0)) as good, sum("DefectQuantity") as ng, '
                                   f'max("OperationEndTime") as t from ksx."OperationEnd" where "LotID" in ({inl}) group by 1, 2')
            starts = ledger_rows(ctx, f'select distinct on ("LotID") "LotID", "OperationID", "LotCreatedQuantity" as q '
                                      f'from ksx."OperationStart" where "LotID" in ({inl}) order by "LotID", "OperationStartTime"')
            route = ledger_rows(ctx, 'select distinct h."ItemID", l."OperationID", l."OperationSequence" as seq, '
                                     'lower(cast(l."LastOperationIndicator" as text)) in (\'true\', \'t\', \'y\', \'1\') as last '
                                     'from ksx."RoutingHeader" h join ksx."RoutingLine" l on l."RoutingID" = h."RoutingID" '
                                     f'where h."ItemID" in ({", ".join(lit(x) for x in items)})')
    except DbError as e:
        raise db_error(e)
    seq = {(r["ItemID"], r["OperationID"]): float(r["seq"] or 0) for r in route}
    last = {r["ItemID"]: r["OperationID"] for r in route if r["last"]}
    by_lot: dict = {}
    for o in ops:
        by_lot.setdefault(o["LotID"], {})[o["OperationID"]] = o
    start = {r["LotID"]: r for r in starts}
    lo = str(kw.get("from") or ""); hi = str(kw.get("to") or "")
    if len(hi) == 10:                                   # 날짜만 쓴 끝일은 그날 포함(⑥ 2026-12-14, v1.7)
        hi = (date.fromisoformat(hi) + timedelta(days=1)).isoformat()
    rows, stage, ratios = [], {}, []
    for k in links:
        st = start.get(k["hsg"]) or {}
        q0 = float(st.get("q") or 0) or None
        chain = [(k["hsg"], k["hsg_item"], op) for op in sorted(by_lot.get(k["hsg"], {}), key=lambda x: seq.get((k["hsg_item"], x), 99))]
        chain += [(k["fg"], k["fg_item"], op) for op in sorted(by_lot.get(k["fg"], {}), key=lambda x: seq.get((k["fg_item"], x), 99))]
        lop = last.get(k["fg_item"])
        fin = by_lot.get(k["fg"], {}).get(lop) if lop else None
        done = bool(fin)
        tfin = str(fin["t"])[:10] if fin else ""
        if (lo and (not done or tfin < lo)) or (hi and (not done or tfin >= hi)):
            continue
        good = float(fin["good"] or 0) if fin else None
        ng = sum(float(by_lot[l][op]["ng"] or 0) for l, _, op in chain)
        y = round(100 * good / q0, 1) if done and q0 else None
        if y is not None:
            ratios.append(good / q0)
        miss = round(q0 - good - ng, 1) if done and q0 is not None else None
        rows.append({"투입LOT": k["hsg"], "투입품목": k["hsg_item"], "완제품LOT": k["fg"], "완제품품목": k["fg_item"],
                     "투입공정": st.get("OperationID"), "투입수량": q0, "최종공정": lop, "최종양품": good,
                     "LOT수율(%)": y, "불량합": ng, "미기록손실": miss, "완료": done, "최종완공일": tfin or None,
                     "단계": " → ".join(f"{op} {float(by_lot[l][op]['good'] or 0):,.0f}" for l, _, op in chain)})
        if done and q0:
            for l, it, op in chain:
                a = stage.setdefault(op, {"공정": op, "순서": (0 if l == k["hsg"] else 1, seq.get((it, op), 99)), "양품합": 0.0,
                                          "불량합": 0.0, "투입합": 0.0})
                a["양품합"] += float(by_lot[l][op]["good"] or 0)
                a["불량합"] += float(by_lot[l][op]["ng"] or 0)
                a["투입합"] += q0
    fin_rows = [r for r in rows if r["LOT수율(%)"] is not None]
    stages = []
    for a in sorted(stage.values(), key=lambda a: a["순서"]):
        stages.append({"공정": a["공정"], "양품합": a["양품합"], "불량합": a["불량합"],
                       "누적수율(%)": round(100 * a["양품합"] / a["투입합"], 1) if a["투입합"] else None})
    summary = {"완료LOT수": len(fin_rows), "진행LOT수": len(rows) - len(fin_rows),
               "평균수율(%)": round(100 * sum(ratios) / len(ratios), 1) if ratios else None,
               "투입합": sum(r["투입수량"] or 0 for r in fin_rows), "최종양품합": sum(r["최종양품"] or 0 for r in fin_rows),
               "미기록손실합": sum(r["미기록손실"] or 0 for r in fin_rows), "단계별(완료 LOT)": stages}
    notes = []
    if summary["미기록손실합"]:
        notes.append(f"투입 − 최종 양품 − 공정 불량 = {summary['미기록손실합']:,.0f}개 — 불량으로 기록되지 않은 손실(시료·이관·기록 누락 확인)")
    if any(r["투입수량"] is None for r in rows):
        notes.append("투입 LOT의 착공 기록이 없거나 사용자 권한 제한(공장) 범위 밖인 LOT이 있음 — 그 LOT은 수율 계산에서 뺌")
    prov = {"store": "원장 ProductionPerformanceItem·ProductionPerformance(계보) + OperationStart(투입) + OperationEnd(공정 양품·불량) + 라우팅",
            "rule": "LOT 추적 수율 = 최종 공정(라우팅 마지막) 완공 양품 ÷ 투입 LOT 첫 착공 투입 수량, 최종 공정까지 끝난 LOT의 평균. "
                    "공정 양품율·직행률(FPY)은 KPI PR03(get_kpi) — 수율을 물으면 질문의 뜻으로 고른다(2026-12-04 컨설턴트 승인)",
            "summary": summary, "notes": notes or None, "lot": lotID, "item": itemID, "from": kw.get("from"), "to": kw.get("to")}
    return result(rows, prov, ctx.scope.describe(), False)


TOOLS = {"sql_query": sql_query, "get_struct": get_struct, "get_bom_tree": get_bom_tree,
         "get_cleansing_history": get_cleansing_history, "production_output": production_output,
         "lot_quantity": lot_quantity, "defect_breakdown": defect_breakdown,
         "lot_yield": lot_yield, "order_progress": order_progress}
