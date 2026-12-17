"""데이터 사전 — 질문과 관련된 원장 테이블·열(한글 이름)·코드 값(원천 코드 대응)·연결 키를 답변 전에 모델에 준다.

실측(④ 2026-12-01)에서 SQL 오류·0행의 근본 원인은 모델이 원장 구조를 모른 채 SQL을 먼저 쓴 것이었다:
  - 열 이름을 일반 영어로 짐작(Status·IntroductionDate·GoodQty·ParentItemID) — 원장은 KS X 9101 이름(취득일=AcquisitionDate)
  - 코드 값을 질문의 현장 코드로 찾음(보류 'H', 알람 'A101') — 원장에는 S2에서 바꾼 표준 코드(HOLD, EQ-003-01)
  - 연결 키를 짐작(OperationStart.ProductionOrderID) — 실제는 LotID로 Lot을 거쳐야 함
명사 카드(S4)·코드 매핑(S2)·원장 카탈로그에 이미 있는 정보를 '질문 해석' 단계에서 붙여 주는 것(스키마 연결)이 근본 해결이다.
"""
from __future__ import annotations

import glob
import json
import os
import re

import yaml

CONCEPT = re.compile(r'<[^>]*/codelist/([^/>]+)/[^>]*>.*?skos:prefLabel "([^"]+)"@ko')
GENERIC = {"MES", "ERP", "QMS", "마스터", "헤더", "상세", "코드", "공통코드", "이력", "정의", "원장", "사본", "참조", "집계", "현재고"}
PARTICLE = re.compile(r"(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|별|중|인데|이고|이며)$")


class Dictionary:
    def __init__(self, repo: str, cards_dir: str = "ontologies/catalog/nouns", code_map: str = "mapping/impix/s2_plan.yaml",
                 sources: str = "mapping/impix/s1/s1_config.yaml", codelist: str = "ontologies/vocab/*codelist.ttl",
                 source_codes: str = "mapping/impix/s1/s1_extract_IMPIX.json",
                 source_views: str = "mapping/impix/s9/source_views.yaml", xref: str = "mapping/impix/xref.csv",
                 company_codes: str = "mapping/impix/company_codes.csv", sop_links: str = "mapping/impix/sop_links.yaml"):
        self.cards = {}
        for f in sorted(glob.glob(os.path.join(repo, cards_dir, "*.json"))):
            c = json.load(open(f, encoding="utf-8"))
            self.cards[c["noun"]] = c
        self.src_codes: dict[str, set[str]] = {}          # 원천 코드 그룹 → 표준 코드 그룹
        self.src_vals: dict[str, set[str]] = {}           # 표준 코드 그룹 → 원천 코드 값(A101·H …)
        self.code_words: dict[str, set[str]] = {}         # 코드 이름의 낱말 → 표준 코드 그룹
        groups = {}
        try:
            s2 = yaml.safe_load(open(os.path.join(repo, code_map), encoding="utf-8")) or {}
        except OSError:
            s2 = {}
        # S2 매핑 명세의 열 뜻(이 회사에서 그 열에 무엇을 넣었나) — 예: Lot.ProducedQuantity = 양품 + 불량(표준 정의, 2026-12-07 결정 #48).
        # (④ 실측 MO261005001에서 생산수량 칸에 양품이 들어 있어 표준 뜻대로 불량을 뺀 답이 틀렸다 — 매핑을 표준 정의로 바로잡음)
        self.notes: dict[str, dict[str, list[str]]] = {}
        comments = {}
        try:
            for t in json.load(open(os.path.join(repo, source_codes), encoding="utf-8")).get("tables") or []:
                for c in t.get("columns") or []:
                    if c.get("comment"):
                        comments[(f'{t["schema"]}.{t["table"]}', c["name"])] = c["comment"]
        except (OSError, ValueError):
            pass
        # 원천 — 명사마다 어느 원천 테이블에서 왔는지(S2 명세 source + S1 테이블 설명)와 그 기록의 성격(source_views).
        # 같은 현상을 두 원천이 다르게 기록할 수 있어(고장: 설비 상태 등록 vs 설비 알람) 질문자가 염두에 둔 원천을 가린다.
        self.origin: dict[str, list[str]] = {}
        tcomments = {}
        try:
            for t in json.load(open(os.path.join(repo, source_codes), encoding="utf-8")).get("tables") or []:
                if t.get("comment"):
                    tcomments[f'{t["schema"]}.{t["table"]}'] = t["comment"]
        except (OSError, ValueError):
            pass
        # S2 ID 대응표(xref) — 원천 공장·사업장·창고 코드 → 표준 ID. 원장에는 표준 ID만 있어 "ERP·MES 공장 코드를 표준 공장 ID로"
        # 같은 질문은 원장 조회로 답할 수 없다(2차 Q-SC01-20). 대응표를 사전에 붙인다(2026-12-04 컨설턴트 승인).
        self.xref: dict[str, list[str]] = {}
        to_noun = {"enterprise": "Enterprise", "site": "Site", "plant": "Plant", "wh_plant": "WarehouseLocation"}
        try:
            import csv
            for r in csv.DictReader(open(os.path.join(repo, xref), encoding="utf-8")):
                n = to_noun.get(r.get("xref") or "")
                if not n:
                    continue
                s = f'{r["src_system"]} {r["src"]} → {r["ksx"]}' + (f'({r["note"]})' if r.get("note") else "")
                if r["xref"] == "wh_plant":
                    s = f'창고 {r["src"]} → 공장 {r["ksx"]}' + (f'({r["note"]})' if r.get("note") else "")
                if s not in self.xref.setdefault(n, []):
                    self.xref[n].append(s)
        except OSError:
            pass
        try:
            self.views = (yaml.safe_load(open(os.path.join(repo, source_views), encoding="utf-8")) or {}).get("views") or {}
        except OSError:
            self.views = {}
        for sp in s2.get("specs") or []:
            noun = self._card_noun(str(sp.get("noun", "")).split(".")[0])
            src = str(sp.get("source", ""))
            if noun and src:
                o = f"{src.split('.')[0].upper()} {tcomments.get(src, '')}({src})".replace(" (", "(")
                if o not in self.origin.setdefault(noun, []):
                    self.origin[noun].append(o)
            for attr, v in (sp.get("map") or {}).items():
                col = v.get("from") if isinstance(v, dict) else (v if isinstance(v, str) and re.fullmatch(r"\w+", v) else None)
                note = (v.get("note") if isinstance(v, dict) else None) or comments.get((src, col))
                if noun and note:
                    sysname = src.split(".")[0].upper()
                    self.notes.setdefault(noun, {}).setdefault(attr, [])
                    txt = f"{sysname}: {note}"                       # 원천 열 이름은 빼고 시스템만(원칙 D5, 결정 #72)
                    if txt not in self.notes[noun][attr]:
                        self.notes[noun][attr].append(txt)
        try:
            for m in s2.get("codes") or []:
                self.src_vals.setdefault(m["ksx_group"], set()).update(str(k) for k in (m.get("map") or {}))
                groups[(m["system"], m["group"])] = m["ksx_group"]
        except (KeyError, TypeError):
            pass
        # 원천 코드명(S1 원천 분석): '다이캐스팅기'(MES EQP_GRP DCM) → EquipmentLargeClass
        try:
            d = json.load(open(os.path.join(repo, source_codes), encoding="utf-8"))
            for r in (d.get("codes") or {}).get("masters") or []:
                g = groups.get((r["system"], r["group"]))
                if g:
                    self._words(r.get("name") or "", g)
        except (OSError, ValueError):
            pass
        # 코드 이름 → 그룹: '고장' → EquipmentState(DOWN 정지(고장)), '보류' → LotState(HOLD).
        # 근거는 S2 공통코드 확정본 하나(회사 적용 코드의 회사 이름·표준 이름 — D-13 ④ 2026-12-05). 확정본에 없는 그룹만 온톨로지 코드 목록(SKOS)으로.
        self.company_codes: list[dict] = []
        try:
            import csv
            self.company_codes = [r for r in csv.DictReader(open(os.path.join(repo, company_codes), encoding="utf-8")) if r.get("apply") == "Y"]
        except OSError:
            pass
        covered = set()
        for r in self.company_codes:
            covered.add(r["group"])
            for label in {r.get("company_name") or "", r.get("name") or ""}:
                self._words(label, r["group"])
        for f in sorted(glob.glob(os.path.join(repo, codelist))):
            for line in open(f, encoding="utf-8"):
                m = CONCEPT.search(line)
                if m and m.group(1) not in covered:
                    self._words(m.group(2), m.group(1))
        # 매뉴얼의 업무 용어 → 데이터(SOP 연결표 terms, S2 대조 결과 — 2026-12-05). 현업 매뉴얼은 업무 말로만 쓰므로
        # '수기 입고'·'양품 잔량'·'불량 유형 미상' 같은 말을 원장 값으로 잇는 근거는 연결표다.
        self.biz: list[dict] = []
        try:
            for t in (yaml.safe_load(open(os.path.join(repo, sop_links), encoding="utf-8")) or {}).get("terms") or []:
                std = str(t.get("standard") or "")
                noun = self._card_noun(re.split(r"[.(= ]", std, 1)[0]) if std else None
                words = [w for w in re.split(r"[\s()·,'\"]+", str(t.get("term") or "")) if len(w) >= 2]
                self.biz.append({**t, "noun": noun, "words": words})
        except OSError:
            pass
        # S1 원천 테이블의 업무 의미(현장 용어) → 명사: "제조오더(생산지시)" → ProductionOrder, "착공(Track-In)" → OperationStart
        self.field: dict[str, set[str]] = {}
        try:
            for t in (yaml.safe_load(open(os.path.join(repo, sources), encoding="utf-8")) or {}).get("noun_hints") or []:
                nouns = {self._card_noun(n) for n in t.get("nouns") or []} - {None}
                for w in re.split(r"[\s()·,=/]+", str(t.get("meaning") or "")):
                    if len(w) >= 2 and w not in GENERIC:
                        self.field.setdefault(w, set()).update(nouns)
        except OSError:
            pass

    def _words(self, label: str, group: str):
        for w in re.split(r"[\s()·,/]+", label):
            if len(w) >= 2:
                self.code_words.setdefault(w, set()).add(group)

    def _card_noun(self, n: str) -> str | None:
        n = n.rstrip("*")
        for cand in (n, re.sub(r"(Header|Line)$", "", n), "impix:" + n):
            if cand in self.cards:
                return cand
        return None

    @staticmethod
    def _terms(q: str) -> list[str]:
        out = []
        for w in re.findall(r"[가-힣]+|[A-Za-z][A-Za-z0-9_\-]*", q):
            w = PARTICLE.sub("", w)
            if len(w) >= 2:
                out.append(w)
        return out

    def link(self, question: str, k: int = 3, extra: list[str] | None = None) -> list[str]:
        """질문 → 관련 명사(어휘 일치: 명사 이름·열 한글 이름·원천 코드). 벡터 후보(extra)를 앞에 둔다."""
        terms = self._terms(question)
        codes = set(re.findall(r"\(([A-Z0-9]{1,6})\)|\b([A-Z]\d{3})\b", question))
        codes = {a or b for a, b in codes}
        scores = {}
        for n, c in self.cards.items():
            sc = 0
            ko = c.get("ko") or ""
            for t in terms:
                if t.lower() == n.lower():
                    sc += 8                                           # LOT·BOM처럼 영문 명사 그대로
                elif t == ko or (len(ko) >= 2 and ko in t):
                    sc += 6
                elif len(t) >= 2 and t in ko:
                    sc += 3
                hit = sum(1 for a in c.get("attributes") or [] if t in (a.get("ko") or ""))
                if hit:
                    sc += 4 if len(t) >= 4 else 1                     # '검증결과코드'처럼 긴 열 이름 일치는 강하게, '수량'은 약하게
            for g in (x["group"] for x in c.get("codes") or []):
                if codes & self.src_vals.get(g, set()):
                    sc += 8                                           # 현장 코드가 이 명사의 코드 값
                if any(g in self.code_words.get(t, ()) for t in terms):
                    sc += 6                                           # 질문의 말이 이 명사의 코드 이름(고장 = DOWN)
            for b in self.biz:
                if b["noun"] == n and self._biz_hit(b, question):
                    sc += 7                                           # 매뉴얼 업무 용어(연결표)
            for t in terms:
                for w, ns in self.field.items():
                    if n in ns and (t == w or (len(w) >= 2 and w in t)):
                        sc += 5                                       # 현장 용어(S1 업무 의미)
                        break
            if sc >= 3:
                scores[n] = sc
        ranked = [n for n, _ in sorted(scores.items(), key=lambda x: -x[1])]
        out = []
        for n in (extra or []) + ranked:
            if n in self.cards and n not in out:
                out.append(n)
        return out[:k + len(extra or [])][: max(k, len(extra or []))]

    @staticmethod
    def _biz_hit(b: dict, question: str) -> bool:
        """업무 용어가 질문에 있나 — '수기 입고(직접 입력 생산입고)'는 '수기 입고'·'직접 입력 생산입고' 모두."""
        q = question.replace(" ", "")
        term = str(b.get("term") or "")
        forms = {re.sub(r"\([^)]*\)", "", term)}
        m = re.match(r"(.*?)(\S+)\(([^)]*)\)(.*)", term)
        if m:                                   # 괄호 안 말이 앞말을 대신: '직접 입력 생산입고'
            forms.add(m.group(3) + m.group(4))
        forms.add(re.sub(r"[()]", "", term))
        return any(f.replace(" ", "") and f.replace(" ", "") in q for f in forms)

    def biz_terms(self, question: str) -> list[str]:
        """질문에 나온 매뉴얼 업무 용어 → 연결표의 뜻(현업 답변 → 원장 값). '기록 없음'은 판단할 수 없다고 답하게 한다."""
        out = []
        for b in self.biz:
            if not self._biz_hit(b, question):
                continue
            if b.get("result") == "기록 없음":
                out.append(f"업무 용어 '{b['term']}': {b.get('answer', '')} — 해당 기록이 시스템에 없다(연결표 판정: 기록 없음). 기록이 없는 내용은 지어내지 않는다"
                           + (f" — {b['note']}" if b.get("note") else " — 이 말로 묻는 부분은 '기록이 없어 판단할 수 없음'으로 답한다"))
            else:
                out.append(f"업무 용어 '{b['term']}' = 원장 {b.get('standard', '')} (현업: {b.get('answer', '')})"
                           + (f" — {b['note']}" if b.get("note") else ""))
        return out

    def render(self, noun: str, card: dict) -> str:
        """get_noun_card 결과(원장 sql_tables·code_values 포함) → 짧은 사전 항목."""
        c = self.cards.get(noun) or card
        ko = {a["en"]: a.get("ko", "") for a in c.get("attributes") or []}
        vals = card.get("code_values") or {}
        lines = [f"■ {noun}({c.get('ko', '')}) — {c.get('definition', '')}".rstrip(" —")]
        for t, cols in (card.get("sql_tables") or {}).items():
            parts = []
            for col in cols:
                if col in ("EnterpriseID", "SiteID", "CreatorID", "CreationDateTime", "ModifierID", "ModificationDateTime") \
                        or col.endswith("SequenceNo"):
                    continue
                p = f"{col}({ko[col]})" if ko.get(col) else col
                if self.notes.get(noun, {}).get(col) and col not in vals:      # 코드 열은 코드 값이 뜻을 대신
                    p += "[" + "; ".join(self.notes[noun][col][:2]) + "]"      # 이 회사에서의 뜻(S2 명세)
                if col in vals:
                    p += "{" + " | ".join(vals[col][:12]) + "}"
                parts.append(p)
            lines.append(f"  {t}: " + ", ".join(parts))
        refs = [f"{r['attr'].replace('EnterpriseID, ', '')} → {r['target']}" for r in c.get("references") or []]
        if refs:
            lines.append("  연결: " + "; ".join(refs[:8]))
        if self.origin.get(noun):
            lines.append("  원천: " + "; ".join(self.origin[noun][:3]))
        for v in self.views.get(noun) or self.views.get(noun.split(":")[-1]) or []:   # 확장 명사(impix:LotInventory)도 이름으로(결정 #89)
            lines.append("  원천 성격: " + v)
        if self.xref.get(noun):
            sysn = sorted({x.split(" ")[0] for x in self.xref[noun] if not x.startswith("창고")} | ({"창고"} if any(x.startswith("창고") for x in self.xref[noun]) else set()))
            lines.append(f"  원천 ID 대응({'·'.join(sysn)} 코드 → 표준 ID): 원장에는 표준 ID만 있다 — ksx_ontology__get_noun_card(noun={noun})의 "
                         "provenance.id_map(S2 대응표, 사용자 범위의 공장만)을 조회해 인용")
        from ksxmcp.core import dictionary_text         # 원칙 D5: 원천 테이블·열 이름은 모델에게 보이지 않는다(결정 #72)
        return "\n".join(dictionary_text(l) for l in lines)

    def rules(self, nouns: list[str]) -> list[str]:
        """사전에 함께 보일 판단 규칙(source_views의 _규칙) — 관련 명사가 있을 때만."""
        out = []
        if {"EquipmentState", "Alarm"} & set(nouns):
            out += self.views.get("_fault_rule") or []
        if {"OperationEnd", "ProductionPerformance", "ProductIncoming", "Lot", "ProductionPerformanceItem"} & set(nouns):
            out += self.views.get("_production_rule") or []
        if {"ProductionPerformanceQuality", "OperationEnd", "ProductionPerformance"} & set(nouns):
            out += self.views.get("_defect_rule") or []
        if {"ProductionPerformanceQuality", "ProductionPerformance"} & set(nouns):
            out += self.views.get("_inspection_rule") or []          # 결정 #89 ⑥: '검사 실적' = 검사수량이 기록된 생산실적
        if {"Lot", "OperationEnd", "OperationStart", "ProductionPerformance", "ProductionPerformanceItem"} & set(nouns):
            out += self.views.get("_yield_rule") or []
        if {"Lot", "LotInventory", "Inventory", "ProductRelease"} & set(nouns):
            out += self.views.get("_inventory_rule") or []
        joins = self.views.get("_joins") or {}
        for n in nouns:                                  # 연결 경로(1회차 2026-12-06) — 다른 표·Extension에 있는 열
            out += [x for x in joins.get(n) or [] if x not in out]
        from ksxmcp.core import dictionary_text
        return [dictionary_text(x) for x in out]


_CACHE: dict[str, Dictionary] = {}


def get_dictionary(repo: str) -> Dictionary:
    if repo not in _CACHE:
        _CACHE[repo] = Dictionary(repo)
    return _CACHE[repo]
