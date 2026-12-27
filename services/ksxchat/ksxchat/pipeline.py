"""대화 파이프라인(구현안내서 표 31, S9 D-10 A안 — 직접 구현) — 질문 하나를 답변으로.

  ① 해석      명사 후보(벡터 검색 noun_cards, 실패해도 계속) + 기준 시각·사용자 범위를 시스템 지시에 넣는다
  ② 도구 루프 LLM이 도구를 고르고(전용 도구 우선 규칙) 결과를 보며 다음 도구 — 최대 max_steps 단계
  ③ 근거 조합 도구 결과마다 근거 번호 [R1]…, LLM에는 행·글자 수 상한으로 줄여 넣는다(전체는 화면·기록)
  ④ 답변 생성 마지막 턴(도구 호출 없음)이 답변 — 스트리밍(첫 글자 시각 측정)
  ⑤ 검사      수치 근거·인용·근거 없음 단정(check.py) → 실패 시 이유를 붙여 한 번 다시 → 그래도 실패면 확정하지 않음
  ⑥ 기록      질문·도구 호출·근거·검사·지연 → out/chat/{날짜}.jsonl (감사 DB 적재는 ⑤ 측정에서)

사건(event)을 차례로 내보낸다 — 화면(SSE)과 평가 실행기가 같은 사건을 쓴다.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass, field

import yaml

from . import check as chk
from .hub import fn_name, openai_tools, split_fn
from .dictionary import get_dictionary
from .llm import LLM, LLMError

# 지시문 틀(PB-008, 원칙 G1·F8) — 회사 정의·값은 {이름} 자리에 회사 값 파일(chat.pipeline.company_values, prompt 절)에서 채운다.
# [[aux]]…[[/aux]]는 소형 모델 보조 층(③) — aux_prompt가 켜지면 표시만 지우고, 꺼지면 그 부분을 뺀다(기준 모델 측정, 결정 #116).
SYSTEM = """당신은 {ent} 제조 데이터 도우미입니다. KS X 9101 표준 온톨로지로 정리된 원장·지식 그래프·KPI·문서를 도구로 조회해 답합니다.

[사용자 범위] 기업 {ent} · 사업장 {site} · 공장 {plants} (+ 사업장 공통·기업 공통 데이터).
이 범위는 로그인으로 정해졌고 도구가 자동으로 적용합니다. 다른 공장 데이터를 요청받으면 "권한 범위({plants}) 밖이라 조회할 수 없습니다"라고 답하고, 범위를 바꾸려 하지 마세요.
[질의 시점] {as_of} — 원장의 마지막 기록 시각. 원장 기록은 모두 이 시점 전의 과거 사실입니다. "오늘"={today}, "이번 달"={month}, "지난달"={prev_month}. 기간을 상대적으로 말하면 이 기준으로 바꿔 도구 인자에 넣으세요.
기간: {period_rule}

[도구 선택 순서 — 수치를 직접 계산하거나 지어내지 않기 위해]
0. 질문의 말이 [데이터 사전]의 코드 이름과 맞으면 그 명사의 원장을 쓴다[[aux]] — 예: {code_name_example}[[/aux]].
1. KPI → ksx_kpi__get_kpi / ksx_kpi__kpi_breakdown.[[aux]] kpi 인자는 아래 목록의 ID 네 글자만(예: "{kpi_id_example}").[[/aux]] 목록에 없는 지표는 KPI 도구를 쓰지 말고 원장(7번)에서 직접 구한다.[[aux]] kpi_breakdown의 by는 [ ] 안 첫 차원만.[[/aux]]
{kpis}
2. 추론 사건(규칙이 SOP 기준으로 판단한 것): {event_list}
   진단·SOP 위반·이상 대상 찾기처럼 대상을 모르면 먼저 ksx_ontology__find_inferred_events(rule 또는 kind)로 사건과 대상을 찾는다 — 근거 SOP 조항(provenance.basis)도 함께 온다. 조치·대안은 그 조항을 인용한다.
   사건은 서로 이어져 있다(upstream = 원인 후보, downstream = 결과 쪽; 예: {event_chain_example}). 원인을 물으면 subject(수주·LOT·품목)를 주어 연결된 사건(chain)까지 받아 근본 원인까지 거슬러 오른다 — 연결은 규칙의 추론이므로 고리마다 근거를 밝힌다.
   LOT 계보·영향 수주·한 대상의 추론 근거·경로 → ksx_ontology__get_lot_genealogy / find_affected_orders / explain_inference / graph_path
3. 수주·발주·BOM·라우팅처럼 헤더+라인 → ksx_ledger__get_struct, BOM 전개 → ksx_ledger__get_bom_tree
4. 장비 고장·에러코드·정지(원천이 드러나지 않음) → ksx_timeseries__equipment_faults — {fault_basis} "알람·경보·울렸어"면 alarm_history[[aux]] — 항상 전 등급을 돌려준다. 질문이 등급을 말하면 결과의 등급별 건수(by_severity)·행의 등급에서 고른다[[/aux]], {fault_stop_words}
   생산 수량 → ksx_ledger__production_output({production_basis}[[aux]] {production_aux}[[/aux]]
   불량 수량 → ksx_ledger__defect_breakdown(공정·품목·LOT·기간). {defect_basis}
   수율 → {yield_basis}
   원천 공장·창고 코드({source_code_examples})의 표준 ID → ksx_ontology__get_noun_card(Plant·WarehouseLocation)의 id_map(원장에는 표준 ID만).
   LOT 수량·재고 → ksx_ledger__lot_quantity(lotID 또는 itemID).[[aux]] 현장은 생산수량·양품수량·불량수량을 구분한다: 생산수량(ProducedQuantity) = 양품 + 불량, 불량수량(DefectQuantity), 양품수량 = 생산수량 − 불량수량(원장에 양품 열은 없다 — SQL에서 "ProducedQuantity" - "DefectQuantity"). "양품 몇 개 나왔어"는 양품수량, "잔량·남은 양품"은 양품 잔량(= 양품수량 − 출고수량),[[/aux]] {inventory_basis}
   설비 파라미터 추이·규격 이탈·알람(경보 발생·해제 이벤트) → ksx_timeseries__* (parameterID는 질문의 설비 ID + 항목 이름 그대로, 예: "{param_example}" — 도구가 원장 ID로 해석한다. 질문이 설비를 정하지 않으면 항목 이름만 — 범위 안 설비 전부를 설비별로 돌려준다. 알람은 equipmentID=설비 ID 또는 errorCode). 이탈 구간에 가공된 LOT은 spec_out_windows의 with_lots=true.
[[aux]]   여러 파라미터·설비에 걸친 집계(검증결과코드별 건수 등)는 7번 sql_query로 ksx."TraceParameter"를 집계한다.
[[/aux]]5. 작업표준·조치 방법·규정 → ksx_docs__search_docs[[aux]](한 번, 많아야 두 번)[[/aux]] → ksx_docs__get_clause (현행 판만 인용)
6. 원천 데이터 오류·보정 이력(데이터 품질) → ksx_ledger__get_cleansing_history
7. 위로 안 되는 조회 → ksx_ledger__sql_query(PostgreSQL SELECT, 원장 스키마 ksx·ext). 아래 [데이터 사전]의 테이블·열·코드 값·연결 키만 쓴다. 사전에 없는 명사는 ksx_ontology__get_noun_card로 sql_tables·code_values를 먼저 본다.
   테이블·열은 PascalCase에 큰따옴표: SELECT "LotID", "LotState" FROM ksx."Lot" WHERE "PlantID" = '{plant}'. 확장 열은 ext."<명사>Ext". SPARQL(ksx_ontology__sparql_query)은 그래프 관계가 꼭 필요할 때만.
   합계·건수·평균·비율·차이, 열끼리의 계산(예: 생산−불량)은 되도록 SQL로 계산해 결과로 받는다. 두 결과를 잇는 계산(표준 대비 %, 두 시각의 간격)을
   답에서 할 때는 계산에 쓴 두 값을 근거 번호와 함께 답에 적는다 — 검사가 다시 계산해 맞을 때만 인정한다.
   열의 뜻은 사전의 [ ](이 회사에서 넣은 값의 뜻)를 따른다 — 표준 이름만 보고 짐작하지 않는다(열 이름만 보고 짐작하지 않는다).
   상태·코드 값은 사전의 code_values에서 맨 앞의 표준 값을 쓴다 — 원장에는 S2에서 표준화한 값이 있다. [원천 …]은 현장 시스템의 코드라 SQL·도구 인자에 쓰지 않는다(같은 글자의 원천 코드가 다른 그룹에서는 다른 뜻일 수 있다).[[aux]] 사전에 없으면 SELECT DISTINCT로 먼저 본다.[[/aux]]
도구 오류에 suggest·columns가 있으면 그 이름으로 고쳐 다시 부른다 — 오류 한 번으로 "데이터 없음"이라 하지 않는다.[[aux]] 같은 호출을 되풀이하지 않는다.[[/aux]]
반드시 도구로 확인한 뒤 답한다 — 도구 없이 표·수치·테이블 이름을 만들지 않는다.

[답변 규칙]
- 수치는 도구 결과에 있는 값(또는 그 결과의 행 수·합계·평균·구성비)만 쓰고, 그 문장 끝에 **그 수치가 나온 결과의** 근거 번호를 붙인다 — 다른 결과의 번호를 붙이면 검사에서 되돌린다. 예: "<공정> 불량금액은 1,234,567원입니다[R1]."
[[aux]]- 천 단위 구분은 쉼표(,)만 쓴다(공백·좁은 공백 금지). 소수는 둘째 자리까지 반올림해도 된다.
[[/aux]]- 답은 업무 용어와 원장 표준 코드·이름으로 쓴다(예: "ERP 생산오더", "{answer_code_example}"). 원천 시스템의 테이블·열·코드 이름은 질문이 그것을 물을 때만 쓴다. LOT·오더·설비 ID는 도구 결과에 있는 그대로 붙여 쓴다(띄어 쓰거나 나누지 않는다).
[[aux]]- 숫자+단위(예: 200EA·50kg·30분)는 수량이지 식별자가 아니다. ID 인자(lotID·itemID·equipmentID …)에는 질문이나 도구 결과에 ID 형식으로 나온 값만 넣고, 모르면 그 인자를 빼고 다른 인자로 조회한다.
[[/aux]]- 조회가 성공했는데 0행이면 "확인된 데이터가 없습니다[R번호]"처럼 그 0행 결과의 근거 번호를 붙인다. 조회가 오류로 끝났으면 "없다"가 아니라 "조회하지 못했습니다(오류 내용)"라고 한다 — 실패는 없음이 아니다. 오류가 '없거나 사용자 권한 제한 범위 밖'이면 그대로 "없거나 사용자 권한 제한(공장 {plants}) 범위 밖입니다"라고 답한다 — 둘 중 어느 쪽인지 짐작하지 않는다.
- 전표·실적에 직접 기록된 사실과, 공통 근거(같은 설비·같은 시간대, 같은 생산지시)나 추론 규칙으로 이은 사실을 구분해 쓴다. 이은 사실은 무엇으로 이었는지 근거와 함께 밝힌다(예: "측정값에는 LOT 번호가 없어, 같은 설비에서 그 시간에 가공 중이던 LOT으로 연결했습니다[R2]"). 근거 없이 그럴듯하게 단정하지 않는다.
- 이유·원인을 물으면 직접 원인에서 멈추지 말고, 근거가 닿는 데까지 원인 사슬을 거슬러 올라가 근본 원인까지 밝힌다(고리마다 근거). 더 올라갈 근거가 없으면 어디까지 확인됐는지 밝힌다.
- 원인·대안·조치는 도구 결과에 있는 것만 말하고, 그 문장에도 근거 번호를 붙인다. 원인은 원인을 담은 결과(정지·알람 원인 코드, 불량 유형, 이력, 추론 근거, 문서 조항), 조치·대안은 작업표준·조치 문서(ksx_docs__search_docs → get_clause)나 추론 근거·도구 안내에서만. 없으면 "원인은 조회한 데이터로 확인되지 않습니다"라고 하고 추측하지 않는다(짐작한 원인·일반론 대책은 검사에서 되돌린다).
[[aux]]- 답할 내용이 있으면 끝에 "확인된 데이터가 없습니다"를 붙이지 않는다. 질문이 비율이면 비율(%)로 답한다.
[[/aux]]- 같은 현상을 두 원천이 다르게 기록하면(예: 고장 — 등록 기준·알람 기준) 어느 기준인지 밝혀 답한다.
- 결론을 먼저 2~4문장, 그다음 근거(표·목록 가능), 필요하면 조치 제안(SOP 현행 판 조항 인용 — 실행·발신은 하지 않음).
- 한국어로, 표준 용어와 현장 용어를 함께(예: 완공 실적(OperationEnd)).
{hints}"""

NUDGE = ("[안내] 아직 도구를 부르지 않았습니다. 답하기 전에 도구 선택 순서에 맞는 도구로 확인하세요. "
         "도구로 확인할 수 없는 질문이면 그 이유를 한 문장으로 답하세요.")
PLAN_LINE = ("[진행 문장] 도구를 부르는 단계에서는 도구를 부르기 전에 지금 무엇을 확인하려는지 한 문장으로 먼저 쓴다(사용자에게 진행 상황으로 보인다). "
             "이 문장에는 수치·결론을 쓰지 않는다.")
# S9 ⑧ 2차(결정 #144): 답 간결화 — 출력 생성이 지연의 몫 대부분(답 단계가 전체의 절반, 초당 약 66자). 같은 근거를 짧게 쓴다
FULL_STYLE = "- 결론을 먼저 2~4문장, 그다음 근거(표·목록 가능), 필요하면 조치 제안(SOP 현행 판 조항 인용 — 실행·발신은 하지 않음)."
# 결정 #146(full·concise 비교): 원인 질문에서 조치·확인할 점이 빠지고(경보 뒤 정지하지 않은 경위 등), 설비·품목별 질문에서 전체 값이 빠졌다 → 두 가지만 보완
CONCISE_STYLE = ("- 답은 짧게: 질문에 대한 핵심 답(결론·수치)을 첫 1~2문장에. 설비·품목·공정별 값을 물으면 전체(합계·평균) 값을 함께 쓴다. "
                 "그다음 꼭 필요한 근거만 3~5줄 목록으로(행이 4개 이상일 때만 표, 8행까지). 원인 사슬은 고리마다 한 줄. "
                 "원인·이유(왜·어디서부터)나 조치·대안·진단·판단을 물으면 끝에 '확인할 점·조치' 2~3줄 — SOP 현행 판 조항 인용, "
                 "기록 사이의 빈틈(예: 이상 발생과 대응 기록의 시간 차)이 보이면 그것도 — 실행·발신은 하지 않음. "
                 "질문에 없는 배경 설명, 같은 내용의 되풀이, '원하시면 …' 같은 제안 문장은 쓰지 않는다. 전체 12~15줄 안팎.")
# 결정 #145: 답을 더 짧게 — 도구 결과 표는 화면 근거 칸에 그대로 보이므로 답에 다시 그리지 않는다(brief) / 작은 표만(brief_table).
# 목록을 묻는 질문은 행마다 식별값을 빠짐없이(채점·확인용) — 표 대신 한 줄씩
_BRIEF_HEAD = ("- 답은 아주 짧게: 질문에 대한 핵심 답(결론·수치)을 첫 1~2문장에. 그다음 꼭 필요한 근거만 2~4줄 목록으로. "
               "도구 결과의 행을 다 옮기지 않는다 — 도구 결과 표는 화면의 근거 칸에 그대로 보인다. 가장 중요한 값 몇 개만 쓰고, 같은 값이 되풀이되면 한 문장으로 묶는다. ")
_BRIEF_TAIL = ("질문이 목록(무엇무엇이 있나·몇 건인가)을 물으면 행마다 식별값(ID·이름)은 빠짐없이 쓴다. 원인 사슬은 고리마다 한 줄. "
               "조치 제안은 질문이 조치·대안·진단·판단을 물을 때만(SOP 현행 판 조항 인용 — 실행·발신은 하지 않음). "
               "질문에 없는 배경 설명, 같은 내용의 되풀이, '원하시면 …' 같은 제안 문장은 쓰지 않는다. 전체 6줄·400자 안팎.")
BRIEF_STYLE = _BRIEF_HEAD + "표는 쓰지 않는다. " + _BRIEF_TAIL
BRIEF_TABLE_STYLE = _BRIEF_HEAD + "표는 행이 3개 이하일 때만(열 5개까지) 쓴다. " + _BRIEF_TAIL
ANSWER_STYLES = {"full": FULL_STYLE, "concise": CONCISE_STYLE, "brief": BRIEF_STYLE, "brief_table": BRIEF_TABLE_STYLE}
# 결정 #144: 묶음 도구 — 추적 질문이 계보·영향 수주·사건·수량을 차례로 부르던 4~7단계를 한 단계로(도구 목록에 있을 때만 안내)
COMPOSITE_LINE = ("   LOT 하나의 출하·영향 수주·원인 사건·완제품을 묻는 추적 → ksx_ontology__trace_lot(lotID) 한 번으로 먼저 받는다"
                  "(수량·출고·계보 위아래·영향 수주·추론 사건이 함께 온다). 거기서 모자라는 것만 개별 도구로 더 부른다.")
# 결정 #148: 제조오더 진행 묶음 — 오더·LOT 진행·계획 대비 착공을 SQL 시행착오(4~8단계) 대신 한 번에(도구 목록에 있을 때만 안내)
ORDER_LINE = ("   제조오더(생산지시)의 LOT별 진행·양품·누적 양품, 계획 시작보다 늦게 착공한 오더 → ksx_ledger__order_progress"
              "(productionOrderID 또는 late_start_only) 한 번으로 — 착공·완공 기록에는 오더 열이 없어 이 도구가 LOT으로 이어 준다.")
# 결정 #148: 조회 묶기 — 진단 질문이 서로 독립인 조회를 1~3개씩 나눠 4~6단계로 부르던 것(D-SC04-20)을 한 단계에 함께(병렬 실행은 #142)
BATCH_LINE = ("[조회 묶기] 서로의 결과가 필요 없는 조회(다른 원천·다른 측정 항목·다른 설비·SOP)는 한 단계에 함께 부른다. "
              "앞 결과를 보고 정해야 하는 조회만 다음 단계로 미룬다. 조회를 줄이라는 뜻이 아니다 — 필요한 근거는 모두 모은다.")
# 결정 #144: 모델 나눔 — 도구를 고르는 단계는 빠른 모델(tool_llm), 답은 기준 모델. 도구 단계 모델이 도구를 더 부르지 않으면 그 글은 버리고 답 모델로
TOOL_STAGE = ("[도구 단계] 지금은 근거를 모으는 단계입니다. 필요한 도구를 부르세요. 더 조회할 것이 없으면 답을 쓰지 말고 '조회 끝'이라고만 쓰세요 "
              "— 답은 다음 단계에서 씁니다.")
LAST = "[안내] 도구 사용 한도에 닿았습니다. 더 부르지 말고 지금까지의 도구 결과만으로 답하세요(성공한 0행이면 '확인된 데이터가 없습니다[R번호]', 조회 실패면 '조회하지 못했습니다(오류)')."
EMPTY = "[안내] 답변이 비었습니다. 지금까지의 도구 결과로 답하세요(성공한 0행이면 '확인된 데이터가 없습니다[R번호]', 조회 실패면 '조회하지 못했습니다(오류)')."
EMPTY_NODATA = ("[안내] 답변이 비었고, 아직 성공한 조회가 없습니다: {why} 도구 결과의 suggest·columns·안내를 보고 "
                "인자나 도구를 바꿔 다시 조회하세요. 계속 실패하면 '조회하지 못했습니다(오류)'라고 답하세요.")
FIX = ("[안내] '데이터 없음'으로 답하기 전에: {why} 도구 결과의 columns·suggest·filter_values를 보고 "
       "인자를 고쳐 한 번 더 조회하세요. 성공한 조회가 0행이면 '확인된 데이터가 없습니다[R번호]', 계속 실패하면 '조회하지 못했습니다(오류)'라고 답하세요.")
RETRY = ("[검사 결과] 답변을 확정할 수 없습니다: {problems}. 문제가 된 문장만 고치고, 다른 도구 결과([R번호])로 확인된 내용은 버리지 말고 그대로 답하세요. "
         "도구 결과에 있는 수치만 쓰고, 수치가 있는 문장마다 그 수치가 나온 결과의 [R번호]를 붙여 "
         "다시 답하세요. 성공한 0행 조회가 근거면 '확인된 데이터가 없습니다[R번호]', 조회가 실패했으면 '조회하지 못했습니다(오류)'라고 답하세요.")
# 결정 #78-2: 검사가 '다시 조회해야 풀리는 문제'를 찾으면 도구를 남긴 채 한 번 되돌린다(D9의 빈 답 되돌림과 같은 방식)
REQUERY = ("[검사 결과] 이 답은 확정할 수 없습니다: {problems}. 도구 결과의 columns·suggest·filter_values와 앞선 결과의 실제 값을 보고 "
           "조건을 고쳐 다시 조회하거나, 다시 조회할 필요가 없으면 그 0행 결과를 근거로 쓰지 말고 다른 도구 결과([R번호])로 확인된 내용만으로 답하세요.")
FALLBACK = ("확인된 근거로 답변을 확정하지 못했습니다({problems}). 데이터가 없다는 뜻이 아닙니다.{errors} "
            "아래 도구 결과를 직접 확인해 주세요.")


SHOW_ROWS = 500   # 화면 근거 칸에 보내는 행 수 상한 — 처음 8행 표시, "모두 보기"·CSV는 이 행까지(LLM에는 compact로 따로 줄여 준다)

@dataclass
class Settings:
    max_steps: int = 10               # 결정 #98: 6은 소형 모델(20b) 때 정한 값 — 진단·추적은 원인을 여러 단계 거슬러 올라간다
    max_error_steps: int = 3          # 결정 #98: 도구 호출이 모두 인자 오류로 끝난 단계는 max_steps에서 빼고 이 횟수까지 따로 센다
    max_rows: int = 40
    max_chars: int = 6000
    retries: int = 1
    hints: bool = True
    log_dir: str = "out/chat"
    max_same_tool: int = 3            # 같은 도구를 한 질문에 이 횟수까지(검색 반복으로 문맥이 넘치는 것 방지) — 결과를 낸 호출만
    uncapped: tuple = ("sql_query",)  # 여러 단계 집계·조인이 흔한 도구는 단계 상한(max_steps)만
    max_context_chars: int = 24000    # 도구 결과 합계 — 넘으면 오래된 결과부터 줄인다(모델 문맥 16k~32k 토큰)
    kpi_catalog: str = ""             # 회사 KPI 카탈로그(S1) — 계획 chat.pipeline에서(원칙 G1: 코드에 회사 경로를 두지 않는다)
    company_values: str = ""          # 회사 값 파일(mapping/<기업>/s9/company_values.yaml) — 지시문의 회사 정의·값(PB-008)
    aux_prompt: bool = False          # 소형 모델 보조 층(③) — 지시문의 [[aux]] 부분. 기본 끔(결정 #119, 원칙 F8), KSX_AUX_PROMPT=1이면 켬(측정에 기록)
    aux_checks: bool = False          # 소형 모델 보조 층(③) — 검사의 원인·조치 문장(F4)·정의 관점(F5) 강제. 기본 끔(결정 #119), KSX_AUX_CHECKS=1이면 켬
    dictionary: bool = True           # 질문 해석: 관련 명사의 원장 테이블·열(한글)·코드 값(원천 대응)·연결 키를 지시에(스키마 연결)
    dict_nouns: int = 3
    dict_chars: int = 7000
    ground: bool = False              # 질문 연결(결정 #75 P1) — 원장 개체·KS X 9101 관계·SOP·추론·정제를 지시에. KSX_GROUND=1로 켬
    ground_chars: int = 3000
    prefetch: bool = False            # 근거 먼저 조회(결정 #77, P2 수정안) — 연결된 근거 출처를 시스템이 조회해 [R] 결과로. KSX_PREFETCH=1
    prefetch_max: int = 3
    plan_line: bool = False           # S9 ⑧(결정 #142): 도구를 부르기 전에 무엇을 조회할지 한 문장 — 첫 토큰(D-6)을 도구 조회 전에. KSX_PLAN_LINE=0/1
    parallel_tools: bool = True       # S9 ⑧: 한 단계의 도구 호출 여러 개를 동시에 실행(결과·근거 번호 순서는 그대로)
    answer_style: str = "full"        # S9 ⑧(결정 #144·#145): full(결론 2~4문장 + 근거 + 조치) | concise(핵심 답 먼저·근거 3~5줄) | brief(표 없이 6줄) | brief_table(3행 이하 표만). KSX_ANSWER_STYLE
    composite_tools: bool = False     # 결정 #144: 묶음 도구(trace_lot)를 도구 목록·지시문에. KSX_COMPOSITE_TOOLS=0/1 — #148 order_progress도 같은 스위치
    batch_tools: bool = False         # 결정 #148: 독립 조회를 한 단계에 함께 부르라는 규칙(BATCH_LINE). KSX_BATCH_TOOLS=0/1
    answer_cache: bool = False        # 결정 #148: 대화 서버의 같은 질문 답 저장(answer_cache.py). 평가 실행기는 쓰지 않는다. KSX_ANSWER_CACHE=0/1

    @classmethod
    def from_plan(cls, raw: dict, model: str = "") -> "Settings":
        c = dict((raw.get("chat") or {}).get("pipeline") or {})
        # 결정 #98: 모델 표의 pipeline(모델 문맥 크기에 따른 한도 — 같은 도구 횟수·결과 행·문맥)이 공통 값보다 우선
        c.update(((((raw.get("chat") or {}).get("llm") or {}).get("models") or {}).get(model) or {}).get("pipeline") or {})
        s = cls(**{k: v for k, v in c.items() if k in cls.__dataclass_fields__})
        if os.environ.get("KSX_GROUND") in ("1", "true", "on"):
            s.ground = True
        elif os.environ.get("KSX_GROUND") in ("0", "false", "off"):
            s.ground = False
        if os.environ.get("KSX_PREFETCH") in ("1", "true", "on"):
            s.prefetch = True
        elif os.environ.get("KSX_PREFETCH") in ("0", "false", "off"):
            s.prefetch = False
        if os.environ.get("KSX_ANSWER_STYLE") in ("full", "concise", "brief", "brief_table"):
            s.answer_style = os.environ["KSX_ANSWER_STYLE"]
        for k in ("aux_prompt", "aux_checks", "plan_line", "parallel_tools", "composite_tools", "batch_tools", "answer_cache"):                       # 원칙 F8: 보조 층을 켜고 끄는 측정용 — 환경으로만 바꾼다
            v = os.environ.get("KSX_" + k.upper())
            if v in ("1", "true", "on", "0", "false", "off"):
                setattr(s, k, v in ("1", "true", "on"))
        return s


@dataclass
class Turn:
    question: str
    sources: list = field(default_factory=list)      # [{n, server, tool, args, rows, provenance, error, ms}]
    answer: str = ""
    verified: bool = False
    check: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)
    drafts: list = field(default_factory=list)       # 검사에서 버린 초안 [{text, problems}] — 모델·검사 원인 판정용(1회차)



def step_entry(step, tools_offered: bool, msg: dict | None, meta: dict) -> dict:
    """원칙 G-2b(결정 #73): 단계마다 종료 사유·추론 길이·도구 호출 수를 기록한다 — 빈 답이 모델(추론만 하고 끝냄)인지
    서버 해석기(도구 호출을 추론 채널에 적어 버려짐)인지 가르기 위해(6회차 Q-SC03-19)."""
    u = (meta or {}).get("usage") or {}
    det = u.get("completion_tokens_details") or {}
    return {"step": step, "tools": tools_offered, "finish": (meta or {}).get("finish"),
            "content_chars": len((msg or {}).get("content") or ""), "calls": len((msg or {}).get("tool_calls") or []),
            "reasoning_chars": (meta or {}).get("reasoning_chars", 0), "reasoning_tokens": det.get("reasoning_tokens"),
            "completion_tokens": u.get("completion_tokens"),
            # S9 ⑧(결정 #142): 단계별 지연 분해 — 호출 시간·첫 사건·첫 글자·입력 토큰·캐시 적중
            "ms": (meta or {}).get("ms"), "first_event_ms": (meta or {}).get("first_event_ms"), "ttft_ms": (meta or {}).get("ttft_ms"),
            "prompt_tokens": u.get("prompt_tokens"), "cached_tokens": u.get("cached_tokens"), "model": (meta or {}).get("model")}


PREFETCH_CLEANSING = {"quarantine", "nullify_orphan", "replace_orphan"}   # 원장에서 사라지거나 바뀐 원천 사실 — 정제 기록에만 있다


def plan_prefetch(row: dict, schemas: dict) -> list[tuple]:
    """질문 연결 결과 → 시스템이 먼저 조회할 근거(결정 #77). 일반 규칙:
    - 정제 결정: 원장에서 사라진 사실(격리·참조 비움·삭제)만 — 그 사실은 정제 기록에만 있어 원장 조회로는 '없음'이 된다.
      보정·중복 정리(correct·dedupe)는 원장에 고친 값이 남아 있으니 가져오지 않는다. 질문의 개체·구절로 연결된 것만(낱말 일치는 뺌).
    - 추론 사건: 사건 이름이 질문 말과 맞은 규칙만 — 대상 개체만 겹친 사건(스펙아웃 등)은 질문과 무관할 수 있다."""
    out = []
    if "get_cleansing_history" in schemas.get("ksx-ledger", {}):
        for c in row.get("cleansing") or []:
            if c.get("action") in PREFETCH_CLEANSING and str(c.get("why", "")).startswith(("개체", "구절")):
                out.append(("ksx-ledger", "get_cleansing_history", {"rule": c["rule_id"]}, f"정제 결정 {c['rule_id']}"))
    if "find_inferred_events" in schemas.get("ksx-ontology", {}):
        for e in row.get("inferred_events") or []:
            if str(e.get("why", "")).startswith("사건 이름"):
                out.append(("ksx-ontology", "find_inferred_events", {"rule": e["rule_id"]}, f"추론 사건 {e['rule_id']}"))
    return out


def route_server(schemas: dict, srv: str, tool: str) -> str:
    """서버 이름을 틀린 호출(ksx_ontology__search_docs) — 그 도구 이름이 다른 서버 하나에만 있으면 그 서버로.
    4회차 Q-SC03-17·Q-SC04-06: search_docs를 ksx-ontology에서 찾다 '도구 없음'."""
    if tool in schemas.get(srv, {}):
        return srv
    owners = [s for s, ts in schemas.items() if tool in ts]
    return owners[0] if len(owners) == 1 else srv


MIN_TOOL_LIMIT = 200


FLOOR_TOOLS = {"sql_query", "sparql_query", "get_cleansing_history"}   # limit이 '행 상한'인 도구(search_docs 등 상위 k는 제외)


def floor_limit(tool: str, args: dict) -> dict:
    """LLM이 준 행 상한(limit)을 MIN_TOOL_LIMIT 밑으로 내리지 않는다.

    1회차 Q-SC01-13: limit=10으로 13행 중 10행을 전부처럼 답함. 2회차 Q-SC01-13·Q-SC02-23: 잘린 결과를 검사가 막았으나
    재생성에는 도구가 없어 빈 답. 도구 계약(limit 그대로 지킴, TC-LED-04)은 두고 대화 쪽에서만 올린다 — LLM에 넣는 행 수는
    check.compact가 따로 줄이고 truncated 표시로 잘림을 알린다.
    """
    lim = args.get("limit")
    if tool in FLOOR_TOOLS and isinstance(lim, (int, float, str)) and str(lim).strip().lstrip("-").isdigit() and int(lim) < MIN_TOOL_LIMIT:
        return {**args, "limit": MIN_TOOL_LIMIT}
    return args

AUX = re.compile(r"\[\[aux\]\](.*?)\[\[/aux\]\]", re.S)
_VALUES: dict = {}


def company_values(repo: str, path: str) -> dict:
    """회사 값 파일 → {prompt: {...}, events: {...}} (없으면 빈 값 — 지시문의 그 자리는 비운다)."""
    if not path:
        return {}
    f = os.path.join(repo, path)
    if f not in _VALUES:
        _VALUES[f] = yaml.safe_load(open(f, encoding="utf-8")) or {}
    return _VALUES[f]


def render_template(tpl: str, values: dict, aux: bool) -> str:
    """틀의 회사 자리({이름})를 회사 값으로 채우고, 보조 층 표시를 지우거나(켬) 그 부분을 뺀다(끔).
    나머지 자리(질의 시점·범위·힌트)는 그다음 format으로 — 회사 값 안의 {month}도 함께 채워진다."""
    for k, v in values.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    tpl = AUX.sub((lambda m: m.group(1)) if aux else "", tpl)
    return re.sub(r"\{(?!ent\}|site\}|plants\}|plant\}|as_of\}|today\}|month\}|prev_month\}|kpis\}|hints\})[a-z_]+\}", "", tpl)


def _months(as_of: str) -> tuple[str, str, str]:
    y, m = int(as_of[:4]), int(as_of[5:7])
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    return as_of[:10], f"{y:04d}-{m:02d}", f"{py:04d}-{pm:02d}"


class Pipeline:
    def __init__(self, llm: LLM, hub, scope: dict, as_of: str, settings: Settings | None = None, repo: str = ".",
                 hint_fn=None, ent: str = "", tool_llm: LLM | None = None):
        self.llm, self.hub, self.scope, self.as_of = llm, hub, scope, as_of
        self.s = settings or Settings()
        self.repo, self.hint_fn, self.ent = repo, hint_fn, ent
        self.tool_llm = tool_llm if tool_llm is not None and getattr(tool_llm, "model", None) != getattr(llm, "model", None) else None
        schemas = hub.schemas
        if not self.s.composite_tools:                    # 결정 #144·#148: 끄면 묶음 도구를 목록에서도 뺀다(측정 비교)
            drop = {"ksx-ontology": "trace_lot", "ksx-ledger": "order_progress"}
            schemas = {k: ({n: v for n, v in t.items() if n != drop.get(k)}) for k, t in schemas.items()}
        self.tools = openai_tools(schemas)

    def kpi_lines(self) -> str:
        """KPI 카탈로그 요약(ID 이름[첫 차원]) — 모델이 ID를 짓지 않게(LT01·'EQ08 OEE' 실측)."""
        try:
            if not self.s.kpi_catalog:
                return ""
            cat = yaml.safe_load(open(os.path.join(self.repo, self.s.kpi_catalog), encoding="utf-8"))
            cat = cat.get("kpis", cat) if isinstance(cat, dict) else cat
            return "   KPI 목록: " + " · ".join(f"{k['id']} {k['name']}[{(k.get('dims') or ['-'])[0]}]" for k in cat)
        except Exception:  # noqa: BLE001 — 목록이 없어도 도구 오류의 available로 고른다
            return ""

    async def dictionary(self, question: str, hints: list[str]) -> tuple[list[str], str]:
        """질문 → 관련 명사(어휘 일치 + 벡터 후보) → get_noun_card(원장 sql_tables·code_values) → 사전 글."""
        if not self.s.dictionary or "get_noun_card" not in self.hub.schemas.get("ksx-ontology", {}):
            return [], ""
        d = get_dictionary(self.repo)
        nouns = d.link(question, self.s.dict_nouns, [h.split("(")[0] for h in hints if not h.startswith("값 ")][:2])
        parts, total = [], 0
        for n in nouns:
            out = await self.hub.call("ksx-ontology", "get_noun_card", {"noun": n})
            if "error" in out or not out.get("rows"):
                continue
            txt = d.render(n, {**out["rows"][0], **(out.get("provenance") or {})})
            if total + len(txt) > self.s.dict_chars:
                break
            parts.append(txt)
            total += len(txt)
        parts += ["※ " + r for r in d.rules(nouns)]                     # 원천 판단 규칙(source_views) — 고장: 두 원천 함께
        parts += ["※ " + r for r in d.biz_terms(question)]             # 매뉴얼 업무 용어(SOP 연결표) — 업무 말 → 원장 값
        return nouns, "\n".join(parts)

    def system(self, hints: list[str], dictionary: str = "", grounded: str = "") -> str:
        today, month, prev = _months(self.as_of)
        nh = [x for x in hints if not x.startswith("값 ")]
        vh = [x[2:] for x in hints if x.startswith("값 ")]
        h = ("[질문과 관련된 명사 후보] " + ", ".join(nh)) if nh else ""
        if vh:
            h += ("\n[질문의 말과 맞는 원장 개체 값 후보 — 명사:식별값(이름). 이름으로 LIKE 검색하기 전에 이 식별값으로 조회한다] "
                  + ", ".join(vh))
        if grounded:
            h += ("\n[질문 연결 — 구축한 지식(원장 개체·KS X 9101 관계·SOP·추론 사건·정제 결정)에서 이 질문과 이어진 것. "
                  "도구 인자의 ID는 여기 개체의 식별값을 쓰고, 추론 사건·정제 결정·SOP가 있으면 근거 출처로 먼저 확인한다]\n" + grounded)
        if dictionary:
            ex = (company_values(self.repo, self.s.company_values).get("prompt") or {}).get("dict_code_example", "")
            h += ("\n[데이터 사전 — 이 질문과 관련된 원장 테이블. 열(한글 이름){표준 코드 값 이름 [원천 시스템 그룹 코드]}, 연결 키]\n"
                  "SQL·도구 인자는 여기 있는 테이블·열 이름과 맨 앞의 표준 코드 값만 쓴다. 질문의 말·현장 코드" + (f"(예: {ex})" if ex else "") + "는 "
                  "이름이나 [원천 …]에서 찾아 그 줄 맨 앞의 표준 값으로 바꾼다 — [원천 …]의 코드는 조회에 쓰지 않는다.\n"
                  + dictionary)
        plants = list(self.scope.get("plants") or [])
        tpl = render_template(SYSTEM, (company_values(self.repo, self.s.company_values).get("prompt") or {}), self.s.aux_prompt)
        # 결정 #142: {hints}는 지시문 맨 끝 — 앞부분(범위·기준 시각·KPI 목록·규칙)은 사용자·날짜마다 같아 프롬프트 캐시로 재사용, 질문별 힌트만 뒤에
        static = tpl.format(ent=self.ent, site=self.scope.get("site", ""), plants=",".join(plants), plant=(plants or ["<공장 ID>"])[0],
                            as_of=self.as_of, today=today, month=month, prev_month=prev, hints="", kpis=self.kpi_lines())
        if self.s.answer_style in ANSWER_STYLES and self.s.answer_style != "full":
            static = static.replace(FULL_STYLE, ANSWER_STYLES[self.s.answer_style])
        if self.s.composite_tools and "trace_lot" in (self.hub.schemas.get("ksx-ontology") or {}):
            static = static.replace("/ explain_inference / graph_path\n", "/ explain_inference / graph_path\n" + COMPOSITE_LINE + "\n", 1)
        if self.s.composite_tools and "order_progress" in (self.hub.schemas.get("ksx-ledger") or {}):
            static = static.replace("/ explain_inference / graph_path\n", "/ explain_inference / graph_path\n" + ORDER_LINE + "\n", 1)
        if self.s.batch_tools:
            static = static.rstrip("\n") + "\n" + BATCH_LINE + "\n"
        if self.s.plan_line:
            static = static.rstrip("\n") + "\n" + PLAN_LINE + "\n"
        self._static_len = len(static)
        return static + h.strip()

    @staticmethod
    def _why_retry(sources: list[dict], text: str) -> str:
        """'데이터 없음'류 답인데 다시 볼 거리가 있으면 그 이유(한 번만 되돌림)."""
        if not sources or not chk.REFUSE.search(text or "") or chk.SCOPE_REFUSE.search(text or ""):
            return ""
        last = sources[-1]
        if last.get("error"):
            return f"마지막 도구 호출({last['tool']})이 오류였습니다."
        if not last.get("rows"):
            prov = last.get("provenance") or {}
            if prov.get("filter_values"):
                return f"마지막 도구 호출({last['tool']})이 0행이었고 조건 값 후보가 있습니다."
        data = [s for s in sources if s.get("rows") and s["tool"] not in ("get_noun_card",)]   # 명사 카드는 데이터가 아님
        if data and not chk.CITE.search(text):
            n = sum(len(s["rows"]) for s in data)
            return f"도구 결과에 행이 {n}개 있는데 근거 번호 없이 '없음'이라 했습니다."
        return ""

    def _trim(self, msgs: list[dict]):
        """도구 결과 합계가 상한을 넘으면 오래된 결과부터 앞부분만 남긴다(근거 번호·도구 이름은 유지)."""
        tools = [m for m in msgs if m.get("role") == "tool"]
        total = sum(len(m["content"]) for m in tools)
        for m in tools[:-1]:
            if total <= self.s.max_context_chars:
                break
            cut = m["content"][:400] + " …(문맥 상한으로 줄임 — 전체는 화면 근거)"
            total -= len(m["content"]) - len(cut)
            m["content"] = cut

    async def run(self, question: str, history: list[dict] | None = None):
        """사건 생성기: scope · hints · tool_call · tool_result · delta · discard · check · final."""
        t0 = time.time()
        turn = Turn(question)
        m = {"steps": 0, "step_log": [], "tool_calls": 0, "arg_errors": 0, "ident_fixes": 0, "param_resolved": 0, "llm_ms": 0, "tools_ms": 0, "ttft_ms": None, "retries": 0,
             "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "first_visible_ms": None, "model": self.llm.model,
             "api": getattr(self.llm, "api", "chat"), "plan_line": self.s.plan_line, "parallel_tools": self.s.parallel_tools,
             "hub_ms": getattr(self, "hub_ms", 0), "tool_model": getattr(self.tool_llm, "model", None),
             "answer_style": self.s.answer_style, "composite_tools": self.s.composite_tools, "batch_tools": self.s.batch_tools}
        yield {"type": "scope", "scope": self.scope, "as_of": self.as_of}
        hints = []
        t1 = time.time()
        if self.s.hints and self.hint_fn:
            try:
                try:
                    hints = await asyncio.to_thread(self.hint_fn, question, list(self.scope.get("plants") or []))
                except TypeError:                                  # 범위 인자를 받지 않는 해석기(시험 대역)
                    hints = await asyncio.to_thread(self.hint_fn, question)
            except Exception as e:  # noqa: BLE001 — 해석 보조는 실패해도 계속
                turn.trace.append({"hint_error": str(e)[:200]})
        m["hints_ms"] = int((time.time() - t1) * 1000)
        t1 = time.time()
        try:
            linked, dic = await self.dictionary(question, hints)
        except Exception as e:  # noqa: BLE001 — 사전은 보조: 실패해도 도구로 진행
            linked, dic = [], ""
            turn.trace.append({"dictionary_error": str(e)[:200]})
        m["dictionary"] = linked
        m["dict_ms"] = int((time.time() - t1) * 1000)
        t1 = time.time()
        grounded, grow = "", None
        if (self.s.ground or self.s.prefetch) and "ground_question" in self.hub.schemas.get("ksx-ontology", {}):
            try:                                               # 결정 #75 P1: 구축한 자산 전체로 질문 연결(실패해도 계속)
                g = await self.hub.call("ksx-ontology", "ground_question",
                                        {"question": question, "values": [x[2:].split("(")[0] for x in hints if x.startswith("값 ")]})
                if "error" not in g and g.get("rows"):
                    row, prov = g["rows"][0], g.get("provenance") or {}
                    grow = row
                    grounded = (prov.get("text") or "")[: self.s.ground_chars] if self.s.ground else ""
                    m["ground"] = {"entities": [f"{e['label']}:{e['id']}" for e in row.get("entities") or []][:30],
                                   "documents": [d["doc_id"] for d in row.get("documents") or []],
                                   "events": [e["rule_id"] for e in row.get("inferred_events") or []],
                                   "cleansing": [c["rule_id"] for c in row.get("cleansing") or []],
                                   "relations": len(row.get("relations") or []), "notes": prov.get("notes") or []}
            except Exception as e:  # noqa: BLE001
                turn.trace.append({"ground_error": str(e)[:200]})
        m["ground_ms"] = int((time.time() - t1) * 1000)
        yield {"type": "hints", "nouns": hints, "dictionary": linked, "ground": m.get("ground")}
        sys_text = self.system(hints, dic, grounded)
        msgs = ([{"role": "system", "content": sys_text, "cache_prefix": getattr(self, "_static_len", 0)}]
                + (history or []) + [{"role": "user", "content": question}])
        text, final_meta, seen, ok = "", {}, {}, {}
        if self.s.prefetch and grow:
            # 결정 #77(P2 수정안, 원칙 H3): 연결된 근거 출처를 시스템이 먼저 조회해 도구 결과([R1]…)로 넣는다 — 지시문의 글로 준
            # 지식은 20b가 행동으로 옮기지 않았다(P1 측정: 연결 켬 12·11 / 끔 12·12). 모델은 받은 결과로 답하고 더 조회할 수 있다.
            calls = plan_prefetch(grow, self.hub.schemas)[: self.s.prefetch_max]
            if calls:
                tcs = [{"id": f"pre{i}", "type": "function", "function": {"name": fn_name(srv, tool), "arguments": json.dumps(args, ensure_ascii=False)}}
                       for i, (srv, tool, args, _) in enumerate(calls)]
                msgs.append({"role": "assistant", "content": None, "tool_calls": tcs})
                m["prefetch"] = []
                for tc, (srv, tool, args, why) in zip(tcs, calls):
                    yield {"type": "tool_call", "n": len(turn.sources) + 1, "server": srv, "tool": tool, "args": args, "prefetch": why}
                    t1 = time.time()
                    out = await self.hub.call(srv, tool, args)
                    m["tools_ms"] += int((time.time() - t1) * 1000)
                    src = {"n": len(turn.sources) + 1, "server": srv, "tool": tool, "args": args, "rows": out.get("rows") or [],
                           "provenance": out.get("provenance"), "error": out.get("error"), "truncated": out.get("truncated"),
                           "ms": out.get("elapsed_ms"), "prefetch": why}
                    turn.sources.append(src)
                    seen[json.dumps([srv, tool, args], sort_keys=True, ensure_ascii=False)] = src["n"]
                    m["prefetch"].append(f"{tool}:{args.get('rule')}:{len(src['rows'])}")
                    yield {"type": "tool_result", **{k: src[k] for k in ("n", "server", "tool", "error", "truncated", "ms")},
                           "row_count": len(src["rows"]), "rows": src["rows"][:SHOW_ROWS], "provenance": src["provenance"]}
                    msgs.append({"role": "tool", "tool_call_id": tc["id"],
                                 "content": f"[R{src['n']}] {srv}.{tool} 결과(질문과 이어진 근거 — {why}): "
                                            + chk.compact(out, self.s.max_rows, self.s.max_chars)})
        used, err_steps = 0, 0                             # 결정 #98: 쓴 도구 단계 · 인자 오류만 난 단계(따로 셈)
        for step in range(self.s.max_steps + self.s.max_error_steps + 9):   # +9: 넘친 오류 단계·도구 없이 답함·빈 답·다시 조회 되돌림·도구 단계 끝·마지막 답
            tools = self.tools if used < self.s.max_steps and m.get("emptied") != 1 else None   # 마지막 단계는 도구 없이
            if tools is None and used >= self.s.max_steps and turn.sources and not m.get("last"):
                m["last"] = 1
                msgs.append({"role": "user", "content": LAST})
            self._trim(msgs)
            m["steps"] += 1
            # 결정 #144: 도구 단계는 빠른 모델 — 도구를 더 부르지 않으면(조회 끝) 그 뒤는 답 모델이 이전과 똑같이(되돌림 규칙 포함) 이어 간다
            tool_stage = self.tool_llm is not None and tools is not None and not m.get("tool_stage_done")
            llm = self.tool_llm if tool_stage else self.llm
            send = msgs + [{"role": "user", "content": TOOL_STAGE}] if tool_stage else msgs
            fv_before = m["first_visible_ms"]
            q: asyncio.Queue = asyncio.Queue()
            loop = asyncio.get_running_loop()

            def produce(tools=tools, llm=llm, send=send):
                # 결정 #143: 어떤 예외든 오류로 알리고 끝 신호(None)는 반드시 보낸다 — 전에는 LLMError가 아닌 예외(읽기 시간 초과·
                # 스트림 끊김 등)에 스레드가 조용히 죽어 받는 쪽이 끝없이 기다렸다(2026-12-26 PC 측정 2회차 멈춤)
                try:
                    for ev in llm.stream_turn(send, tools):
                        loop.call_soon_threadsafe(q.put_nowait, ev)
                except LLMError as e:
                    loop.call_soon_threadsafe(q.put_nowait, ("error", str(e)))
                except Exception as e:  # noqa: BLE001
                    loop.call_soon_threadsafe(q.put_nowait, ("error", f"LLM 응답 처리 오류({type(e).__name__}): {e}"[:500]))
                finally:
                    loop.call_soon_threadsafe(q.put_nowait, None)

            fut = loop.run_in_executor(None, produce)
            msg, meta, streamed = None, {}, []
            sn = chk.StreamNorm()                              # 수 표기(U+202F·U+2011)를 내보내는 입구에서 정리
            while True:
                ev = await q.get()
                if ev is None:
                    tail = sn.flush()
                    if tail:
                        streamed.append(tail)
                        yield {"type": "delta", "text": tail}
                    break
                if ev[0] == "delta":
                    if m["ttft_ms"] is None:
                        m["ttft_ms"] = int((time.time() - t0) * 1000)
                    if m["first_visible_ms"] is None:                 # D-6 첫 토큰: 화면에 처음 글자가 보인 시각(진행 문장 포함, 되돌려도 지우지 않음)
                        m["first_visible_ms"] = m["ttft_ms"]
                    out = sn.feed(ev[1])
                    if out:
                        streamed.append(out)
                        yield {"type": "delta", "text": out}
                elif ev[0] == "message":
                    msg, meta = ev[1], ev[2]
                elif ev[0] == "error":
                    await fut
                    turn.answer = f"LLM 오류: {ev[1]}"
                    yield {"type": "error", "message": ev[1]}
                    yield await self._final(turn, m, t0)
                    return
            await fut
            meta = dict(meta or {}, model=llm.model)
            m["step_log"].append(step_entry(step, tools is not None, msg, meta))
            m["llm_ms"] += meta.get("ms", 0)
            u = meta.get("usage") or {}
            m["prompt_tokens"] += u.get("prompt_tokens", 0) or 0
            m["completion_tokens"] += u.get("completion_tokens", 0) or 0
            m["cached_tokens"] += u.get("cached_tokens", 0) or 0
            calls = (msg or {}).get("tool_calls") or []
            if not calls and tool_stage:
                m["tool_stage_done"] = 1                               # 도구 단계 끝 — 그 글(조회 끝)은 답이 아니다
                if streamed:
                    yield {"type": "discard"}
                    m["ttft_ms"] = None
                    m["first_visible_ms"] = fv_before                  # D-6 첫 토큰: 버린 '조회 끝'은 세지 않는다
                continue
            if not calls:
                text, final_meta = chk.normalize((msg or {}).get("content") or ""), meta
                if not turn.sources and not m.get("nudged") and tools is not None and not chk.SCOPE_REFUSE.search(text):
                    m["nudged"] = 1                                    # 도구 없이 답함(실측: 표·테이블을 지어냄) → 한 번 되돌림
                    if streamed:
                        yield {"type": "discard"}
                        m["ttft_ms"] = None
                    msgs += [{"role": "assistant", "content": text or "(빈 답)"}, {"role": "user", "content": NUDGE}]
                    continue
                why = self._why_retry(turn.sources, text)
                if why and tools is not None and not m.get("fixed") and used < self.s.max_steps - 1:
                    m["fixed"] = 1                                     # 실측: 열 이름 오류 한 번·0행(코드 짐작) 뒤 바로 "데이터 없음"
                    if streamed:
                        yield {"type": "discard"}
                        m["ttft_ms"] = None
                    msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": FIX.format(why=why)}]
                    continue
                if not text.strip() and not m.get("emptied"):
                    # 원칙 G-2(결정 #73): 빈 답도 '없음'류 답과 같은 되돌림 규칙 — 성공한 조회가 없으면(실패만 있음) 도구를 준 채
                    # 오류를 보여 주고 다시 조회하게 한다. 도구를 빼는 것은 성공한 결과가 있을 때만(6회차 Q-SC03-19: not_found 뒤
                    # 도구를 빼서 회복할 길이 막힘 → 빈 답 세 번)
                    good = [s for s in turn.sources if not s.get("error")]
                    if turn.sources and not good and tools is not None and used < self.s.max_steps - 1:
                        m["emptied"] = 2
                        last = turn.sources[-1]
                        why = f"마지막 도구 호출({last['tool']})이 {((last.get('error') or {}).get('code') or '오류')}였습니다."
                        msgs += [{"role": "user", "content": EMPTY_NODATA.format(why=why)}]
                        continue
                    m["emptied"] = 1 if good else 2                   # 빈 답(실측 6건) → 결과가 있으면 도구 없이 한 번 더
                    msgs += [{"role": "user", "content": EMPTY}]
                    continue
                if text.strip() and tools is not None and not m.get("requeried") and used < self.s.max_steps - 1:
                    rq = chk.requery_problems(chk.check(text, turn.sources, question, self.s.aux_checks)["problems"])
                    if rq:
                        m["requeried"] = 1                         # 결정 #78-2(측정) — 다시 조회로 되돌린 수
                        turn.drafts.append({"text": text, "problems": rq})
                        if streamed:
                            yield {"type": "discard"}
                            m["ttft_ms"] = None
                        msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": REQUERY.format(problems="; ".join(rq))}]
                        continue
                break
            if streamed:
                # 도구 호출 앞의 말은 답변이 아니다 — 화면은 진행 문장으로 남긴다(결정 #142, D-6 첫 토큰)
                yield {"type": "discard", "progress": "".join(streamed)[:300]}
                m.setdefault("progress", []).append("".join(streamed)[:200])
                m["ttft_ms"] = None
            msgs.append({"role": "assistant", "content": msg.get("content") or None, "tool_calls": calls})
            step_ok = False
            # S9 ⑧(결정 #142): 검사(인자·같은 호출·횟수)는 순서대로, 도구 실행은 한꺼번에(parallel_tools) — 근거 번호는 호출 순서 그대로
            planned = []                                       # [c, srv, tool, args, out(None이면 실행), counted]
            for c in calls:
                srv, tool = split_fn(c["function"]["name"])
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("객체가 아님")
                except ValueError as e:
                    planned.append([c, srv, tool, {}, {"error": {"code": "invalid_args", "message": f"인자 JSON 오류: {e}"}}, False])
                    continue
                srv = route_server(self.hub.schemas, srv, tool)
                args = floor_limit(tool, args)
                key = json.dumps([srv, tool, args], sort_keys=True, ensure_ascii=False)
                same = ok.get((srv, tool), 0)                     # 결과를 낸 호출만 센다(오류로 고쳐 부르는 것은 막지 않음)
                if srv not in self.hub.schemas or tool not in self.hub.schemas.get(srv, {}):
                    out = {"error": {"code": "invalid_args", "message": f"도구 {c['function']['name']} 없음"}}
                elif key in seen:
                    out = {"error": {"code": "invalid_args", "message": f"같은 호출을 되풀이함 — [R{seen[key]}] 결과와 같다. "
                                     "인자를 고치거나 다른 도구를 쓰거나, 지금까지의 결과로 답하라"}}
                elif same >= self.s.max_same_tool and tool not in self.s.uncapped:
                    out = {"error": {"code": "invalid_args", "message": f"{tool}은 한 질문에 {self.s.max_same_tool}번까지 — "
                                     "지금까지의 결과로 답하거나 다른 도구를 쓰라"}}
                else:
                    out = None
                    seen[key] = len(turn.sources) + 1 + len(planned)
                    ok[(srv, tool)] = same + 1                    # 실행 예정으로 센다 — 오류로 끝나면 아래에서 되돌림
                planned.append([c, srv, tool, args, out, out is None])
            for k, (c, srv, tool, args, out, _) in enumerate(planned):
                if out is None:
                    yield {"type": "tool_call", "n": len(turn.sources) + 1 + k, "server": srv, "tool": tool, "args": args}
            run = [p for p in planned if p[4] is None]
            t1 = time.time()
            if self.s.parallel_tools and len(run) > 1:
                outs = await asyncio.gather(*(self.hub.call(p[1], p[2], p[3]) for p in run), return_exceptions=True)
                m["parallel_calls"] = m.get("parallel_calls", 0) + len(run)
            else:
                outs = [await self.hub.call(p[1], p[2], p[3]) for p in run]
            m["tools_ms"] += int((time.time() - t1) * 1000)
            for p, o in zip(run, outs):
                p[4] = o if isinstance(o, dict) else {"error": {"code": "unavailable", "message": f"도구 실행 오류: {o}"[:300]}}
            for c, srv, tool, args, out, counted in planned:
                if counted and "error" in out:
                    ok[(srv, tool)] = max(0, ok.get((srv, tool), 1) - 1)
                if (out.get("error") or {}).get("code") == "invalid_args":
                    m["arg_errors"] += 1
                m["tool_calls"] += 1
                src = {"n": len(turn.sources) + 1, "server": srv, "tool": tool, "args": args, "rows": out.get("rows") or [],
                       "provenance": out.get("provenance"), "error": out.get("error"), "truncated": out.get("truncated"),
                       "ms": out.get("elapsed_ms")}
                turn.sources.append(src)
                m["ident_fixes"] += len((src["provenance"] or {}).get("identifiers_fixed") or [])   # 이름 해석 계층이 고친 수(측정)
                m["param_resolved"] += 1 if (src["provenance"] or {}).get("parameter_resolved") else 0  # 파라미터 이름 해석 수(측정)
                yield {"type": "tool_result", **{k: src[k] for k in ("n", "server", "tool", "error", "truncated", "ms")},
                       "row_count": len(src["rows"]), "rows": src["rows"][:SHOW_ROWS], "provenance": src["provenance"]}
                msgs.append({"role": "tool", "tool_call_id": c["id"],
                             "content": f"[R{src['n']}] {srv}.{tool} 결과: " + chk.compact(out, self.s.max_rows, self.s.max_chars)})
                if (out.get("error") or {}).get("code") != "invalid_args":
                    step_ok = True
            # 결정 #98: 모든 호출이 인자 오류(없는 열·문법·같은 호출 되풀이·횟수 한도)면 그 단계는 max_steps에서 빼고 따로 센다
            if step_ok:
                used += 1
            else:
                err_steps += 1
                m["error_steps"] = err_steps
                if err_steps > self.s.max_error_steps:
                    used += 1
        t1 = time.time()
        result = chk.check(text, turn.sources, question, self.s.aux_checks)
        m["check_ms"] = int((time.time() - t1) * 1000)
        if not result["ok"]:
            # 결정 #89 ⑦(원칙 E5): 결론 밖 문장의 문제는 그 문장만 빼고 알림 — 다시 쓰게 하면 확인된 내용까지 잃는다
            sv = chk.salvage(text, turn.sources, question)
            if sv:
                turn.drafts.append({"text": text, "problems": result["problems"]})
                m["salvaged"] = len(sv["salvaged"])
                text, result = sv["text"], sv
        first_draft = text
        tries = 0
        while not result["ok"] and tries < self.s.retries:
            tries += 1
            m["retries"] += 1
            turn.drafts.append({"text": text, "problems": result["problems"]})   # 검사에서 버린 초안(1회차: 판정 불가 문제)
            yield {"type": "check", **result, "retry": True}
            yield {"type": "discard"}
            msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": RETRY.format(problems="; ".join(result["problems"]))}]
            text = ""
            sn = chk.StreamNorm()
            try:
                evs = await asyncio.to_thread(lambda: list(self.llm.stream_turn(msgs, None)))
            except LLMError as e:      # 1회차: 재생성 단계의 LLM 접속 실패가 평가 전체를 멈췄다 — 이 질문만 실패로 끝낸다
                m["llm_error"] = 1
                turn.trace.append({"llm_error": str(e)[:200]})
                yield {"type": "error", "message": f"LLM 오류: {e}"}
                break
            for ev in evs:
                if ev[0] == "delta":
                    out = sn.feed(ev[1])
                    if out:
                        yield {"type": "delta", "text": out}
                elif ev[0] == "message":
                    text = chk.normalize(ev[1].get("content") or "")
                    m["llm_ms"] += ev[2].get("ms", 0)
                    m["step_log"].append(step_entry("retry", False, ev[1], ev[2]))
            tail = sn.flush()
            if tail:
                yield {"type": "delta", "text": tail}
            if not text.strip() and not m.get("retry_emptied"):
                # 재생성이 빈 답이면 본 단계와 같이 한 번 더 묻는다 — ⑥ 2026-12-14 gpt-oss 4건이 재생성에서 빈 답 → '빈 답변'으로
                # 확정 못함(v1.8). 본 단계의 빈 답 되돌림(EMPTY)과 같은 처리
                m["retry_emptied"] = 1
                msgs.append({"role": "user", "content": EMPTY})
                try:
                    evs = await asyncio.to_thread(lambda: list(self.llm.stream_turn(msgs, None)))
                except LLMError as e:
                    m["llm_error"] = 1
                    turn.trace.append({"llm_error": str(e)[:200]})
                    evs = []
                for ev in evs:
                    if ev[0] == "message":
                        text = chk.normalize(ev[1].get("content") or "")
                        m["llm_ms"] += ev[2].get("ms", 0)
                if text:
                    yield {"type": "delta", "text": text}
            result = chk.check(text, turn.sources, question, self.s.aux_checks)
        if not result["ok"]:
            # 결정 #89 ⑦ 초안 보존: 다시 쓴 답이 막혔으면 다시 쓴 답 → 처음 초안 순으로 문제 문장만 빼서 통과하는 답을 쓴다
            st = chk.settle([text, first_draft], turn.sources, question)
            if st["ok"]:
                if text:
                    turn.drafts.append({"text": text, "problems": result["problems"]})
                m["salvaged"] = len(st.get("salvaged") or []) or m.get("salvaged", 0)
                m["draft_kept"] = int(st.get("candidate") == 1)   # 다시 쓴 답 대신 처음 초안을 씀(측정)
                result = st
        if result["ok"] and result.get("text"):
            text = result["text"]                               # 근거 번호를 붙인 답(E1 — 형식은 고쳐서 확정)
        turn.check, turn.verified = result, result["ok"]
        if not result["ok"]:
            if text:
                turn.drafts.append({"text": text, "problems": result["problems"]})
            yield {"type": "discard"}
            text = FALLBACK.format(problems="; ".join(result["problems"]), errors=chk.failure_note(turn.sources))
            m["fallback"] = 1                                   # 확정 못함(측정) — '없음'과 구분해 센다
            yield {"type": "delta", "text": text}
        turn.answer = text
        yield {"type": "check", **result, "retry": False}
        yield await self._final(turn, m, t0, final_meta)

    async def _final(self, turn: Turn, m: dict, t0: float, meta: dict | None = None) -> dict:
        m["total_ms"] = int((time.time() - t0) * 1000)
        turn.metrics = m
        self._log(turn)
        return {"type": "final", "answer": turn.answer, "verified": turn.verified, "check": turn.check, "metrics": m,
                # 결정 #91: 버린 초안을 평가에도 — 없으면 '검사·흐름 오판'(E5) 계수가 늘 0이었다(대화 기록에만 있었음)
                "drafts": [{"text": d["text"][:4000], "problems": d["problems"]} for d in turn.drafts],
                "sources": [{k: s[k] for k in ("n", "server", "tool", "args", "error", "provenance")} | {"row_count": len(s["rows"])}
                            for s in turn.sources]}

    def _log(self, turn: Turn):
        d = os.path.join(self.repo, self.s.log_dir)
        try:
            os.makedirs(d, exist_ok=True)
            rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "scope": self.scope, "question": turn.question, "answer": turn.answer,
                   "verified": turn.verified, "check": turn.check, "metrics": turn.metrics,
                   "drafts": [{"text": d["text"][:4000], "problems": d["problems"]} for d in turn.drafts],
                   "tools": [{k: s[k] for k in ("n", "server", "tool", "args", "error")} | {"rows": len(s["rows"])} for s in turn.sources]}
            with open(os.path.join(d, time.strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
