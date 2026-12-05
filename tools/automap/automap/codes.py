"""S2 공통코드 확정본 — KS X 9101-1 공통코드 워크시트의 회사 열(회사 적용·회사 코드값·회사 코드명)을 채운다.

워크시트는 "그대로 적재하거나 회사 적용 열을 채워 회사 코드로 확정"하도록 만들어졌다(작성기준 시트).
코드 대응표(codes.csv)는 원천 코드 → 표준 코드만 옮기고 코드명(업무 의미)은 남기지 않아,
질문의 '고장'·'보류(H)'·'다이캐스팅기'를 원장의 DOWN·HOLD·CST와 이을 수 없었다(S9 ④ 실측, 결정 D-13).

입력(모두 기존 산출물)
  - 표준 공통코드 워크시트(standards/…공통코드_워크시트.xlsx): 코드그룹목록(코드체계)·공통코드(출처구분)
  - 확장 정의서 공통코드(extensions/<기업>/확장정의서.xlsx): 회사 확장 코드(S2 승인)
  - 매핑 계획 codes 절: 원천 코드 → 표준 코드와 규칙(equal·merge·approx·ext)
  - S1 원천 추출의 코드 마스터(코드명)와 매핑 명세의 열 주석("W:대기 R:진행 …")
  - 매핑 명세의 코드 속성: 어느 그룹을 원장에서 실제로 쓰는가

판정(행마다 상태 하나)
  - 확정(자동)  원천 코드가 대응되는 표준 코드(같은 의미), 표준 예시·근거·국제표준, 고정형 그룹
  - 검토 필요   회사정의 그룹의 코드, 표준 '보완 제안' 코드, 병합·근사 대응 — 제조 컨설턴트가 판단 열을 채움
  - 제외(자동)  IMPIX가 쓰지 않는 그룹, 또는 쓰는 그룹이지만 원천에 대응 코드가 없는 코드(필요하면 Y로)
  - 확장(승인)  확장 정의서의 회사 코드(S2 승인분)
산출물: S2_공통코드확정본_<기업>.xlsx(검토본), company_codes.csv(확정본 — S3 CommonCodeMaster 적재·AI 데이터 사전의 근거)
"""
from __future__ import annotations

import csv
import os
import re
from collections import OrderedDict, defaultdict

from openpyxl import load_workbook

STATUS_ORDER = {"검토 필요": 0, "확정(검토)": 1, "수정(검토)": 1, "제외(검토)": 1, "확정(자동)": 2, "확장(승인)": 3, "제외(자동)": 4}
COLS = ["group", "group_name", "scheme", "code", "name", "name_en", "seq", "parent_group", "parent_code", "origin", "apply", "company_code",
        "company_name", "source", "used_by", "status", "reason", "decision"]


def _rows(path: str, sheet: str) -> list[dict]:
    ws = load_workbook(path, read_only=True, data_only=True)[sheet]
    it = ws.iter_rows(values_only=True)
    head = [re.sub(r"\s+", "", str(h or "")) for h in next(it)]
    out = []
    for r in it:
        if not any(r):
            continue
        out.append({head[i]: r[i] for i in range(min(len(head), len(r)))})
    return out


def _get(row: dict, *keys):
    for k in keys:
        for h, v in row.items():
            if h.startswith(k):
                return v
    return None


def _note_names(note: str) -> dict:
    """열 주석의 코드 풀이 "W:대기 R:진행 H:보류" → {W: 대기, …}."""
    return {m.group(1): m.group(2) for m in re.finditer(r"\b([A-Z0-9_-]{1,10})\s*[:=]\s*([^\s,;/()]+)", note or "")}


def _same(a: str, b: str) -> bool:
    """코드명이 같은 뜻으로 보이는가 — 띄어쓰기·기호를 빼고 같거나 한쪽이 다른 쪽을 품을 때(온도이상 = 온도 이상)."""
    n = lambda t: re.sub(r"[\s·,()/\-_]+", "", t or "")
    x, y = n(a), n(b)
    return bool(x and y) and (x == y or x in y or y in x)


def _review_text(lst, rec, scheme) -> str:
    """검토 사유를 컨설턴트가 바로 판단할 수 있는 말로 — 무엇을 어디로 옮겼고, 무엇을 정하면 되는지."""
    std = f"표준 '{rec['name']}'({rec['code']})"
    label = lambda sc, nm: f"'{nm}'({sc})" if nm else sc
    named = [(sg, sc, nm) for _s, sg, sc, _r, nm in lst]
    srcs = ", ".join(label(sc, nm) for _g, sc, nm in named)
    rollup = all(sg.endswith(":TYPE") for sg, _sc, _nm in named)
    if rollup:
        return (f"IMPIX 상세 코드를 {std} 유형으로 분류함: {srcs}. "
                f"분류가 맞으면 '확정', 다른 유형이면 '수정'.")
    differ = any(nm and not _same(nm, rec["name"]) for _g, _sc, nm in named)
    if len(lst) > 1 and (differ or any(x[3] in ("merge", "approx") for x in lst)):
        return (f"IMPIX에서 따로 쓰는 코드 {len(lst)}개를 {std} 하나로 묶음: {srcs}. "
                f"하나로 봐도 되면 '확정', 나눠 봐야 하면 '수정'(하위 코드 추가).")
    if any(x[3] in ("merge", "approx") for x in lst):
        _g, sc, nm = named[0]
        return (f"IMPIX {label(sc, nm)}와 같은 뜻의 표준 코드가 없어 가장 가까운 {std}에 대응함. "
                f"이 대응이 괜찮으면 '확정', 아니면 '수정'.")
    diff = [(sc, nm) for _g, sc, nm in named if nm and not _same(nm, rec["name"])]
    if diff:
        sc, nm = diff[0]
        return (f"IMPIX '{nm}'({sc}) → {std}: 이름이 달라 같은 뜻인지 확인 필요. "
                f"같은 뜻이면 '확정'(회사 코드명 '{nm}' 유지), 다른 뜻이면 '수정'.")
    if not any(nm for *_x, nm in named) and (rec["origin"] == "보완 제안" or scheme.startswith("회사정의")):
        return (f"IMPIX 원천 코드 {srcs}: 이름이 없어 뜻을 알 수 없음. "
                f"{std}의 뜻이 맞으면 '확정', 아니면 '수정'.")
    return ""


def build(eng, std_dir: str, ext_dir: str | None) -> list[dict]:
    std_ws = next(os.path.join(std_dir, f) for f in sorted(os.listdir(std_dir)) if "공통코드" in f and f.endswith(".xlsx"))
    schemes = {}
    for g in _rows(std_ws, "코드그룹목록"):
        grp = _get(g, "공통코드그룹")
        if grp:
            schemes[grp] = (_get(g, "그룹명") or "", _get(g, "코드체계") or "")

    # 원천 코드명: S1 코드 마스터 + 매핑 명세 열 주석
    names: dict[tuple, str] = {}
    import json
    ext1 = json.load(open(os.path.join(eng.repo, eng.plan["s1_extract"]), encoding="utf-8"))
    for r in (ext1.get("codes") or {}).get("masters") or []:
        names[(r["system"], r["group"], str(r["code"]))] = r.get("name") or ""
    # 계획의 코드 그룹 이름이 원천 코드 마스터의 그룹 이름을 줄여 쓴 것과 다를 때(QMS IQC_DEFECT ↔ qm_code IQC_DEF,
    # CLAIM_DEFECT ↔ CLM_DEF) — 낱말마다 약어 관계(글자 순서 포함)인 그룹만 같은 것으로 본다(PARAM_GRADE ≠ PARAM_KIND)
    masters = {(sy, g) for (sy, g, _c) in names}

    def _abbr(short: str, long: str) -> bool:
        it = iter(long)
        return short[:1] == long[:1] and all(ch in it for ch in short)

    def alias(system: str, group: str):
        a = group.split(":")[0].split("_")
        for sy, g in masters:
            b = g.split("_")
            if sy == system and len(a) == len(b) and all(_abbr(y, x) or _abbr(x, y) for x, y in zip(a, b)):
                return g
        return None
    used: dict[str, list[str]] = defaultdict(list)
    derived: dict[str, set[str]] = defaultdict(set)     # 원천 코드 없이 변환·상수로 만드는 표준 코드(예: 검증결과 OVER_USL)
    for res in eng.results:
        noun = eng.std.nouns[res.noun]
        for a, m in res.maps.items():
            at = noun.attrs.get(a)
            if at and at.code_group:
                k = f"{res.noun}.{a}"
                if k not in used[at.code_group]:
                    used[at.code_group].append(k)
            if m.code:
                col = (m.src or "").split(".")[-1]
                tab = res.table if "." not in (m.src or "") else res.aliases.get((m.src or "").split(".")[0], res.table)
                comment = next((x.get("comment") for x in eng.cols(tab) if x["name"] == col), None)
                for c, nm in {**_note_names(comment), **_note_names(m.note)}.items():   # S1 열 주석 "W:대기 …"·명세 주석
                    names.setdefault((res.system, m.code, c), nm)
            elif at and at.code_group and m.transform:
                # 변환 DSL의 결과 값: case(조건, OVER_USL, …, NORMAL)·const(PRODUCTION) — 따옴표 값('ON')은 원천 값이라 뺀다
                for v in re.findall(r"(?<=[,(])\s*([A-Z][A-Z0-9_-]*)\s*(?=[,)])", m.transform):
                    derived[at.code_group].add(v)

    # 원천 → 표준 대응
    mapped: dict[tuple, list] = defaultdict(list)
    for g in eng.plan.get("codes", []):
        rule = g.get("rule", "equal")
        for sc, kc in (g.get("map") or {}).items():
            r = rule.get(str(sc), "equal") if isinstance(rule, dict) else rule
            if str(kc) == "-":
                continue                                 # 대응 없음(버림) — 표준 코드가 아님
            al = alias(g["system"], g["group"])
            nm = (names.get((g["system"], g["group"], str(sc))) or names.get((g["system"], g["group"].split(":")[0], str(sc)))
                  or (names.get((g["system"], al, str(sc))) if al else None) or "")
            mapped[(g["ksx_group"], str(kc))].append((g["system"], g["group"], str(sc), r, nm))   # DEFECT_CD:TYPE → DEFECT_CD 코드명
    mapped_groups = {g for g, _ in mapped}

    out: list[dict] = []
    seen = set()

    def src_text(lst):
        return "; ".join(f"{s} {sg} {sc}" + (f"({nm})" if nm else "") + ("" if r == "equal" else f" [{r}]") for s, sg, sc, r, nm in lst)

    for row in _rows(std_ws, "공통코드"):
        g, c = _get(row, "공통코드그룹"), _get(row, "공통코드식별자")
        if not g or c is None:
            continue
        c = str(c)
        gname, scheme = schemes.get(g, (_get(row, "그룹명") or "", ""))
        rec = OrderedDict(group=g, group_name=gname, scheme=scheme, code=c, name=_get(row, "공통코드명") or "",
                          name_en=_get(row, "영문명") or "", seq=_get(row, "표시순번") or "",
                          parent_group=_get(row, "상위공통코드그룹") or "", parent_code=_get(row, "상위공통코드식별자") or "",
                          origin=_get(row, "출처구분") or "",
                          apply="", company_code="", company_name="", source="", used_by=", ".join(used.get(g, [])[:6]),
                          status="", reason="", decision="")
        lst = mapped.get((g, c))
        if lst:
            srcnames = {nm for _s, sg, _sc, _r, nm in lst if nm and not sg.endswith(":TYPE")}   # 유형 분류는 표준 유형 이름
            rec.update(apply="Y", company_code=c, company_name=srcnames.pop() if len(srcnames) == 1 else rec["name"],
                       source=src_text(lst))
            # 회사가 실제로 쓰는 원천 코드가 같은 뜻·같은 이름으로 1:1 대응하면 그것이 회사 확정의 근거다
            # (보완 제안·회사정의라도 다시 묻지 않는다). 검토는 뜻이 갈릴 수 있는 경우만 — 병합·근사, 이름이 다름.
            why = _review_text(lst, rec, scheme)
            basis = "IMPIX가 같은 이름의 코드를 실제로 쓰고 있어 그대로 확정" if not why and (
                rec["origin"] == "보완 제안" or scheme.startswith("회사정의")) else ""
            rec.update(status="검토 필요" if why else "확정(자동)", reason=why or basis)
        elif c in derived.get(g, ()):
            sup = rec["origin"] == "보완 제안" or scheme.startswith("회사정의")
            rec.update(apply="Y", company_code=c, company_name=rec["name"], source="(원장 변환: " + ", ".join(used.get(g, [])[:3]) + ")",
                       status="검토 필요" if sup else "확정(자동)",
                       reason=(f"IMPIX 원천에는 없는 코드 — S2 매핑 규칙이 표준 '{rec['name']}'({c})를 넣음"
                               f"({', '.join(used.get(g, [])[:2])}). 표준 예시가 아닌 보완 제안 코드라 "
                               f"IMPIX가 쓰면 '확정', 안 쓰면 '제외'.") if sup else "")
        elif scheme.startswith("표준권고") and (g in mapped_groups or g in used):
            rec.update(apply="Y", company_code=c, company_name=rec["name"], status="확정(자동)",
                       reason="국제표준 코드 — 전체 적재(작성기준: 코드값 변경 없이 전체)")
        elif g in mapped_groups or g in derived:
            rec.update(apply="N", status="제외(자동)", reason="IMPIX 원천에 대응 코드 없음 — 앞으로 쓰면 Y")
        elif g in used:
            rec.update(apply="Y", company_code=c, company_name=rec["name"], status="검토 필요",
                       reason=f"원장에서 쓰는 코드 그룹인데 IMPIX 원천 코드 대응이 없음. "
                              f"표준 '{rec['name']}'({c})를 그대로 쓰면 '확정', 안 쓰면 '제외'.")
        else:
            rec.update(apply="N", status="제외(자동)", reason="IMPIX 원천·원장에 이 그룹을 쓰는 속성 없음")
        out.append(rec)
        seen.add((g, c))

    if ext_dir:
        ext_xl = os.path.join(ext_dir, "확장정의서.xlsx")
        if os.path.exists(ext_xl):
            egroups = {}
            for g in _rows(ext_xl, "코드그룹목록"):
                if _get(g, "공통코드그룹"):
                    egroups[_get(g, "공통코드그룹")] = (_get(g, "그룹명") or "", _get(g, "코드체계") or "")
            for row in _rows(ext_xl, "공통코드"):
                g, c = _get(row, "공통코드그룹"), _get(row, "공통코드식별자")
                if not g or c is None or (g, str(c)) in seen:
                    continue
                c = str(c)
                gname, scheme = egroups.get(g) or schemes.get(g, (_get(row, "그룹명") or "", ""))
                lst = mapped.get((g, c)) or []
                out.append(OrderedDict(group=g, group_name=gname, scheme=scheme, code=c, name=_get(row, "공통코드명") or "",
                                       name_en=_get(row, "영문명") or "", seq=_get(row, "표시순번") or "",
                                       parent_group=_get(row, "상위공통코드그룹") or "", parent_code=_get(row, "상위공통코드식별자") or "",
                                       origin="확장(" + eng.plan["enterprise"] + ")", apply="Y", company_code=c,
                                       company_name=_get(row, "공통코드명") or "", source=src_text(lst),
                                       used_by=", ".join(used.get(g, [])[:6]), status="확장(승인)",
                                       reason="확장 정의서 — S2 승인분", decision=""))
                seen.add((g, c))
    # 상세 코드를 상위 유형으로 묶은 행(:TYPE)은 상세 코드의 계층(상위공통코드)과 같으면 분류가 이미 정해진 것 —
    # 예: MES D-DIM → 상세 DIM-OVR(상위 DIM) → 유형 DIM. 상세 행에서 따로 검토하므로 유형 행은 다시 묻지 않는다.
    parent = {(r["group"], r["code"]): r["parent_code"] for r in out}
    detail_of = {}
    for (kg, kc), lst in mapped.items():
        for sy, sg, sc, _r, _nm in lst:
            if not sg.endswith(":TYPE"):
                detail_of[(sy, sg, sc)] = parent.get((kg, kc))
    for r in out:
        if r["status"] != "검토 필요":
            continue
        lst = mapped.get((r["group"], r["code"])) or []
        if lst and all(sg.endswith(":TYPE") for _s, sg, *_x in lst) and \
                all(detail_of.get((sy, sg.split(":")[0], sc)) == r["code"] for sy, sg, sc, _r, _nm in lst):
            r.update(status="확정(자동)", reason="상세 코드의 상위 유형과 같은 분류 — 상세 코드 행에서 확인")
    # 컨설턴트 판단(계획 company_codes 절) — 사람이 판단한 것은 계획에만 적고 다시 생성한다
    dec = {(d["group"], str(d["code"])): d for d in eng.plan.get("company_codes") or []}
    for r in out:
        d = dec.pop((r["group"], r["code"]), None)
        if not d:
            continue
        kind = d.get("decision", "확정")
        if kind == "제외":
            r.update(apply="N", company_code="", company_name="", status="제외(검토)")
        elif kind == "수정":
            r.update(apply="Y", company_code=str(d.get("company_code") or r["company_code"] or r["code"]),
                     company_name=d.get("company_name") or r["company_name"], status="수정(검토)")
        else:
            r.update(apply="Y", company_code=r["company_code"] or r["code"], company_name=d.get("company_name") or r["company_name"] or r["name"],
                     status="확정(검토)")
        r["decision"] = f"{kind}" + (f" — {d['note']}" if d.get("note") else "")
        r["reason"] = ""                       # 판단 근거는 판단 열에(자동 판정 사유는 판단 전 기준이라 지움)
    for (g, c), d in dec.items():
        eng.issues.append(("오류", f"공통코드 판단 {g}/{c}", "확정본에 없는 코드에 대한 판단"))
    # 적용 코드의 상위 코드도 적용 — 상위가 빠지면 원장 CommonCodeMaster의 상위 참조가 끊기고 분류 체계가 깨진다(2026-12-05 D-13 ③)
    idx = {(r["group"], r["code"]): r for r in out}
    changed = True
    while changed:
        changed = False
        for r in out:
            if r["apply"] != "Y" or not r["parent_group"]:
                continue
            p = idx.get((r["parent_group"], r["parent_code"]))
            if p is None:
                eng.issues.append(("오류", f"공통코드 {r['group']}/{r['code']}", f"상위 코드 {r['parent_group']}/{r['parent_code']}가 확정본에 없음"))
                continue
            if p["apply"] == "Y":
                continue
            if p["status"] == "제외(검토)":
                eng.issues.append(("경고", f"공통코드 {p['group']}/{p['code']}", f"컨설턴트가 제외했으나 적용 코드 {r['group']}/{r['code']}의 상위 코드"))
                continue
            p.update(apply="Y", company_code=p["code"], company_name=p["name"], status="확정(자동)",
                     reason=f"적용 코드의 상위 코드 — 분류 체계 유지({r['group']}/{r['code']})")
            changed = True
    # 대응표가 가리키는데 표준·확장 어디에도 없는 코드 — automap check 오류와 같은 것, 여기서도 드러낸다
    for (g, c), lst in mapped.items():
        if (g, c) not in seen:
            out.append(OrderedDict(group=g, group_name="", scheme="", code=c, name="", name_en="", seq="", parent_group="",
                                   parent_code="", origin="(없음)",
                                   apply="Y", company_code=c, company_name="", source=src_text(lst), used_by="",
                                   status="검토 필요", reason="대응표의 표준 코드가 워크시트·확장 정의서에 없음", decision=""))
    return out


def write(eng, out_dir: str, std_dir: str, ext_dir: str | None) -> list[str]:
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "s1profiler"))
    from s1profiler.output import _sheet

    ent = eng.plan["enterprise"]
    rows = build(eng, std_dir, ext_dir)
    csv_path = os.path.join(out_dir, "company_codes.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLS)
        for r in rows:
            w.writerow([r[k] for k in COLS])

    wb = Workbook()
    wb.remove(wb.active)
    cnt = defaultdict(int)
    for r in rows:
        cnt[r["status"]] += 1
    groups = OrderedDict()
    for r in rows:
        g = groups.setdefault(r["group"], {"name": r["group_name"], "scheme": r["scheme"], "Y": 0, "N": 0, "review": 0,
                                           "used": r["used_by"]})
        g["Y" if r["apply"] == "Y" else "N"] += 1
        g["review"] += r["status"] == "검토 필요"
    used_groups = [k for k, v in groups.items() if v["Y"]]
    summ = [("대상 기업", ent),
            ("목적", "KS X 9101-1 공통코드 워크시트의 회사 열(회사 적용·회사 코드값·회사 코드명)을 채워 회사 코드를 확정한다. "
                   "확정본은 S3 공통코드정보(CommonCodeMaster) 적재와 AI 데이터 사전(코드 이름·원천 코드 대응)의 근거가 된다(결정 D-13)."),
            ("입력", "표준 공통코드 워크시트 · 확장 정의서 공통코드 · 매핑 계획 codes 절 · S1 원천 코드 마스터(코드명) · 매핑 명세 코드 속성"),
            ("코드 행", f"{len(rows)} (표준 워크시트 + 확장)"),
            ("IMPIX가 쓰는 코드 그룹", f"{len(used_groups)} / {len(groups)}"),
            ("상태", ", ".join(f"{k} {cnt[k]}" for k in sorted(cnt, key=lambda x: STATUS_ORDER.get(x, 9)))),
            ("검토 방법", "'검토 필요' 시트의 행마다 판단 열에 '확정'·'수정: <회사 코드값/코드명>'·'제외'를 적는다. "
                       "판단은 매핑 계획(codes 절·company_codes 절)에 옮겨 다시 생성한다 — 사람이 판단한 것은 계획에만"),
            ("완료 기준", "검토 필요 0(모두 판단), 대응표의 표준 코드가 모두 워크시트·확장에 있음, 업무 승인")]
    _sheet(wb, "요약", ["항목", "값"], summ, [26, 110], wrap_cols=(2,))
    head = ["공통코드그룹", "그룹명", "코드체계", "공통코드식별자", "공통코드명", "영문명", "표시순번(화면 정렬)",
            "상위공통코드그룹", "상위공통코드식별자", "출처구분",
            "회사 적용(Y/N)", "회사 코드값", "회사 코드명", "원천 코드 대응(코드명)", "원장 사용 속성", "상태", "사유", "판단(컨설턴트)"]
    ordered = sorted(rows, key=lambda r: (r["group"], STATUS_ORDER.get(r["status"], 9) if False else 0, str(r["seq"]).zfill(4)))
    ws = _sheet(wb, "공통코드", head, [[r[k] for k in COLS] for r in ordered],
                [24, 14, 14, 16, 18, 18, 8, 16, 12, 11, 9, 14, 16, 36, 30, 11, 36, 20], wrap_cols=(14, 15, 17))
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for row in ws.iter_rows(min_row=2):
        for i in (10, 11, 12, 17):
            row[i].fill = yellow
    review = [r for r in ordered if r["status"] == "검토 필요"]
    ws2 = _sheet(wb, "검토 필요", head, [[r[k] for k in COLS] for r in review],
                 [24, 14, 14, 16, 18, 18, 8, 16, 12, 11, 9, 14, 16, 36, 30, 11, 36, 20], wrap_cols=(14, 15, 17))
    for row in ws2.iter_rows(min_row=2):
        row[17].fill = yellow
    _sheet(wb, "코드그룹", ["공통코드그룹", "그룹명", "코드체계", "회사 적용 Y", "N", "검토 필요", "원장 사용 속성"],
           [(k, v["name"], v["scheme"], v["Y"], v["N"], v["review"], v["used"]) for k, v in groups.items()],
           [26, 16, 18, 10, 6, 9, 60], wrap_cols=(7,))
    xl = os.path.join(out_dir, f"S2_공통코드확정본_{ent}.xlsx")
    wb.save(xl)
    return [csv_path, xl]
