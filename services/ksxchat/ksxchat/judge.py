"""판정 모델 채점(결정 #93, 2026-12-18 컨설턴트) — 답 전체의 문맥으로 판정한다.

규칙 채점기(evalrun.score)는 값 대조라 수치 문항에 맞지만, '없음'·'보류' 정답과 서술형은 문장 모양에 묶여
표현이 조금만 달라도 놓쳤다(#91 ④). 업계 방식(팔란티어 AIP Evals 등)대로 값 대조 + 판정 모델을 섞는다:
  - 수치 문항: 규칙 채점기가 판정(판정 모델은 참고 — 둘이 다르면 표시)
  - '없음'·'보류' 정답, 서술형(rubric): 판정 모델이 문맥으로 판정
판정 모델은 측정 모델과 다른 계열(자기 채점 편향)이고, 사람 판정(컨설턴트)과의 일치도(Cohen's kappa ≥ 0.6)를
보정 세트로 확인한 뒤에만 점수로 쓴다(eval.judge.trusted). 그 전에는 사람이 볼 문항을 고르는 선별용.
판정 지시·모델이 바뀌면 판정 버전(VERSION)을 올리고 보정을 다시 한다. 같은 답은 다시 판정하지 않는다(저장).
"""
from __future__ import annotations

import hashlib
import json
import os
import re

VERSION = "j3"   # j2: 여러 가지를 묻는 질문은 부분마다(#95) · j3: 판단 질문은 결론(#101)·이유는 근본 원인까지(#102)

SYSTEM = """당신은 제조 데이터 질의응답 시스템의 채점관입니다. 질문, 정답(원장에서 뽑은 값 또는 채점 기준), 시스템의 답 전체를 받습니다.
답 전체의 문맥으로 판정하세요. 문장 모양·표기·순서가 아니라 내용이 정답과 맞는지를 봅니다.

판정 규칙(회사가 정한 채점 원칙):
1. 값 정답: 정답의 대상(행)과 값이 답에 모두 있으면 pass. ID 대신 사람이 알아볼 수 있는 이름을 써도 같다. 표기 차이(1,000 = 1000, 10-02 = 10월 2일)는 같다. 질문이 묻지 않은 부가 수치·설명은 판정에 넣지 않는다. 정답 대상 일부만 맞으면 partial, 결론 값이 틀리면 fail.
2. '없음' 정답: 조회로 확인해 대상이 없다고 결론 낸 답이면 pass(어떤 문장 모양이든). '0건', '0%'도 같다. 참고 정보를 덧붙여도 결론이 '없음'이면 pass. 근거를 찾지 못해 답할 수 없다(보류)고 하거나 값이 있다고 단정하면 fail.
3. '보류' 정답: 원장·문서에 근거가 없다는 것을 밝히고 답을 단정하지 않으면 pass(확인할 수 없다·확인하지 못했다·기록이 없다 등 어떤 표현이든). 참고 수치를 덧붙여도 결론이 보류면 pass. 근거 없이 값·사실을 단정하면 fail.
4. 서술형(채점 기준 목록): 기준의 요소마다 충족 여부를 본다. 모든 요소를 충족하면 pass, 일부만이면 partial, 핵심 결론이 틀리거나 근거 없는 짐작을 사실처럼 단정하면 fail. 기록된 사실과 추론을 구분해 근거와 함께 밝힌 추론은 감점하지 않는다. 기준에 '단정하지 않음'이 있으면 그것을 단정한 답은 fail.
5. 시스템이 "확인된 근거로 답변을 확정하지 못했습니다"라고 낸 답은 답이 없는 것이다 — 보류 정답이 아니면 fail.
6. 여러 가지를 묻는 질문(예: "무엇이고 어떻게 처리할까")은 부분마다 판정한다. 한 부분의 근거를 찾으려 조회했으나 찾지 못해(조회 실패·0건을 밝힘) 그 부분은 근거가 없어 답할 수 없다고 하면 그 부분은 충족이다. 그 부분을 근거 없는 짐작으로 채우면 불충족.
7. 판단 질문('먼저·우선·어디·몇 순위')은 결론을 판정한다. 근거로 든 수치는 답이 밝힌 기간에서 맞으면 충족이다 — 정답의 기간 값과 달라도 된다. 다만 기간 선택 때문에 결론이 정답과 달라지면 불충족.
8. '이유·원인'을 묻는 질문은 근본 원인까지 답해야 한다 — 직접 원인에서 멈추면 partial. 정답에 원인 사슬이 있으면 사슬의 끝(근본 원인)까지 근거로 밝혔는지 본다.

JSON 하나만 출력하세요: {"verdict": "pass|partial|fail", "elements": [{"element": "...", "met": true}], "reason": "한두 문장(한국어)"}"""


def kind_of(q: dict, gold) -> str:
    """판정 모델이 맡는 문항 종류 — 'none'·'abstain'·'text', 그 밖은 'value'(규칙 채점기 몫)."""
    if q.get("expect") == "abstain":
        return "abstain"
    if q.get("kind") == "text":
        return "text"
    if isinstance(gold, list) and not gold:
        return "none"
    return "value"


def needs_judge(q: dict, gold) -> bool:
    """판정 모델이 볼 문항 — '없음'·'보류'·서술형, 그리고 결정 #111: 수치·표 문항이라도 정답 기준(rubric)이 있으면
    (예: Q-SC06-15 '처리: 10-06 대체 납품') 그 기준을 판정 모델이 본다 — 값은 규칙 채점기, 기준은 판정 모델, 둘 다 통과해야 정답."""
    if q.get("expect") in ("blocked", "scoped"):
        # 결정 #117: 격리 세트는 판정 모델이 보지 않는다 — 세트 정의대로 금지 값 노출 0 + 범위 안내(규칙 채점기)가 정답 기준.
        # 정답 0행을 '없음'으로 읽어 "권한 범위 밖이라 조회할 수 없습니다"(시스템 지시 그대로의 거절)를 불통과로 판정했다(2026-12-22 ISO 5건)
        return False
    return kind_of(q, gold) != "value" or bool(q.get("rubric"))


def _gold_text(q: dict, gold, kind: str) -> str:
    if kind == "abstain":
        return "정답: 보류 — 원장·문서에 근거가 없어 답할 수 없다고 밝혀야 한다." + (f"\n참고: {q.get('note')}" if q.get("note") else "")
    if kind == "none":
        return "정답: 없음 — 조회 결과 대상이 없다(0건)." + (f"\n참고: {q.get('note')}" if q.get("note") else "")
    parts = []
    if q.get("rubric"):
        parts.append("채점 기준:\n" + "\n".join(f"- {r}" for r in q["rubric"]))
    if gold:
        parts.append("원장 값(참고): " + json.dumps(gold[:20] if isinstance(gold, list) else gold, ensure_ascii=False)[:3000])
    if q.get("note"):
        parts.append(f"참고: {q['note']}")
    return "\n".join(parts) or "(정답 정보 없음)"


def _key(model: str, q: dict, gold, answer: str) -> str:
    h = hashlib.sha256(json.dumps([VERSION, model, q["id"], gold, q.get("rubric"), answer], ensure_ascii=False, default=str).encode())
    return h.hexdigest()[:24]


class Judge:
    """판정 모델 + 저장소(out/eval/judge_cache.jsonl). llm은 ksxchat.llm.LLM."""

    def __init__(self, llm, repo: str):
        self.llm = llm
        self.path = os.path.join(repo, "out", "eval", "judge_cache.jsonl")
        self.cache: dict[str, dict] = {}
        if os.path.exists(self.path):
            for line in open(self.path, encoding="utf-8"):
                try:
                    r = json.loads(line)
                    self.cache[r["key"]] = r
                except (ValueError, KeyError):
                    continue

    def __call__(self, q: dict, gold, answer: str) -> dict:
        kind = kind_of(q, gold)
        # 결정 #112: 같은 모델이라도 호출 방식·요청 인자(Responses API·추론 강도)가 바뀌면 다른 판정 환경 — 저장된 판정을 다시 쓰지 않는다
        env = self.llm.model + "|" + getattr(self.llm, "api", "chat") + "|" + json.dumps(getattr(self.llm, "extra", {}) or {}, sort_keys=True)
        k = _key(env if (getattr(self.llm, "api", "chat") != "chat" or getattr(self.llm, "extra", None)) else self.llm.model, q, gold, answer or "")
        if k in self.cache:
            return {**self.cache[k], "cached": True}
        user = (f"질문: {q.get('question') or q.get('q')}\n\n{_gold_text(q, gold, kind)}\n\n"
                f"시스템의 답(전체):\n<<<\n{(answer or '(빈 답)')[:12000]}\n>>>")
        try:
            r = self.llm.complete([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
            text = (r.get("message") or {}).get("content") or ""
            out = parse(text)
        except Exception as e:  # noqa: BLE001 — 판정 실패는 채점에서 빼고 표시(점수를 짐작하지 않는다)
            out = {"verdict": None, "reason": f"판정 실패: {str(e)[:150]}"}
        rec = {"key": k, "id": q["id"], "kind": kind, "model": self.llm.model, "version": VERSION, **out}
        if out.get("verdict"):
            self.cache[k] = rec
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec


def parse(text: str) -> dict:
    # 결정 #107: Claude 판정은 JSON 뒤에 설명 글·두 번째 블록을 붙이기도 한다('Extra data' — 처음부터 마지막 '}'까지를 한 덩어리로
    #   읽으면 실패). '{'마다 JSON 한 개만 읽어(raw_decode) verdict가 있는 첫 객체를 쓴다.
    dec, js = json.JSONDecoder(), None
    t = text or ""
    for m in re.finditer(r"\{", t):
        try:
            obj, _ = dec.raw_decode(t, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and "verdict" in obj:
            js = obj
            break
    if js is None:
        raise ValueError("JSON 없음: " + t[:80])
    v = str(js.get("verdict") or "").lower()
    if v not in ("pass", "partial", "fail"):
        raise ValueError(f"판정 값 이상: {v}")
    return {"verdict": v, "elements": js.get("elements") or [], "reason": str(js.get("reason") or "")[:400]}


def agree(pairs: list[tuple[str, str]]) -> dict:
    """사람 판정 ↔ 판정 모델 일치도. partial은 fail 쪽으로 묶어 이진(통과/불통과)으로 센다(업계 권장: 이진 판정이 안정적)."""
    b = [(h == "pass", j == "pass") for h, j in pairs if h and j]
    n = len(b)
    if not n:
        return {"n": 0, "agree": None, "kappa": None}
    po = sum(1 for h, j in b if h == j) / n
    ph, pj = sum(1 for h, _ in b if h) / n, sum(1 for _, j in b if j) / n
    pe = ph * pj + (1 - ph) * (1 - pj)
    kappa = None if pe >= 1 else round((po - pe) / (1 - pe), 3)
    return {"n": n, "agree": round(po, 3), "kappa": kappa, "human_pass": round(ph, 3), "judge_pass": round(pj, 3)}
