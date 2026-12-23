// 화면 시안용 예시 데이터 — 특정 기업 값이 아니다(원칙 G1). P2 구현에서 MCP 도구 응답으로 바뀐다.

export const SAMPLE_QUESTIONS = [
  "지난주 P1 공장 성형 공정의 OEE가 떨어진 원인은?",
  "LOT L-0412-07의 원자재 계보를 보여줘",
  "이번 달 납기 리스크 사건과 근거 SOP 조항은?",
];

export type Source = { n: number; server: string; tool: string; ms: number; summary: string; rows?: Record<string, string | number>[] };

export const CONVERSATION = {
  question: "지난주 P1 공장 성형 공정의 OEE가 떨어진 원인은?",
  answer: [
    "지난주(12/14~12/20) P1 공장 성형 공정 OEE는 **71.4%**로 목표 85% 대비 13.6%p 낮았습니다 [R1].",
    "",
    "**하락 요인(분해)**",
    "- 가용률 82.1% — 설비 **EQ-M03**의 금형 온도 이상 정지 3회, 누적 6.2시간 [R2][R3]",
    "- 성능률 93.0% — 정상 범위",
    "- 품질률 93.5% — 같은 기간 치수 불량 412개, 대부분 EQ-M03 생산분 [R4]",
    "",
    "**추론 사건**: 규칙 R-031(금형 온도 관리 이탈)이 12/16·12/18에 사건을 냈고, 근거는 SOP-PR-007 4.2항(금형 온도 ±5℃ 유지)입니다 [R5]. 이 사건은 품질 이탈 사건의 **원인 후보**이며, 확정된 원인은 아닙니다.",
  ].join("\n"),
  sources: [
    { n: 1, server: "kpi", tool: "get_kpi", ms: 182, summary: "OEE · P1 · 성형 · 2026-W51", rows: [{ 지표: "OEE", 값: "71.4%", 목표: "85.0%" }, { 지표: "가용률", 값: "82.1%", 목표: "90.0%" }, { 지표: "성능률", 값: "93.0%", 목표: "95.0%" }, { 지표: "품질률", 값: "93.5%", 목표: "99.0%" }] },
    { n: 2, server: "timeseries", tool: "equipment_faults", ms: 240, summary: "EQ-M03 정지 이력 3건", rows: [{ 시작: "12/16 09:12", 분: 142, 사유: "금형 온도 상한 초과" }, { 시작: "12/18 14:40", 분: 165, 사유: "금형 온도 상한 초과" }, { 시작: "12/19 22:05", 분: 65, 사유: "냉각수 유량 저하" }] },
    { n: 3, server: "timeseries", tool: "spec_out_windows", ms: 311, summary: "금형 온도 규격 이탈 구간 5건" },
    { n: 4, server: "ledger", tool: "defect_breakdown", ms: 96, summary: "불량 유형별 수량 — 치수 412 · 외관 58" },
    { n: 5, server: "ontology", tool: "explain_inference", ms: 205, summary: "R-031 · SOP-PR-007 4.2항 · 원인 사슬 2단계" },
  ] as Source[],
};

export const HISTORY = [
  { id: "c1", title: "성형 OEE 하락 원인", when: "오늘 10:42" },
  { id: "c2", title: "L-0412-07 원자재 계보", when: "어제" },
  { id: "c3", title: "12월 납기 리스크", when: "12/19" },
  { id: "c4", title: "EQ-M03 정비 이력", when: "12/18" },
];

export const CODE_CANDIDATES = ["EQ-M03", "EQ-M08", "EQ-N03"];

// 지식 탐색 — 개체·이웃
export const ENTITY = {
  id: "EQ-M03",
  label: "사출 성형기 3호",
  klass: "ksx:Equipment",
  klassLabel: "설비(Equipment)",
  props: [
    ["설비 유형", "사출 성형기"],
    ["공장", "P1"],
    ["공정", "성형(PR-20)"],
    ["상태", "가동"],
    ["최근 정비", "2026-12-12"],
    ["원천", "MES · 설비 마스터"],
  ] as [string, string][],
};

export const GRAPH = {
  nodes: [
    { id: "EQ-M03", label: "EQ-M03\n사출 성형기 3호", kind: "equipment", center: true },
    { id: "PR-20", label: "PR-20\n성형 공정", kind: "process" },
    { id: "P1", label: "P1\n공장", kind: "site" },
    { id: "WO-8812", label: "WO-8812\n작업지시", kind: "order" },
    { id: "WO-8820", label: "WO-8820\n작업지시", kind: "order" },
    { id: "L-0412-07", label: "L-0412-07\nLOT", kind: "lot" },
    { id: "L-0413-02", label: "L-0413-02\nLOT", kind: "lot" },
    { id: "EV-1216", label: "금형 온도 이탈\n12/16", kind: "event" },
    { id: "EV-1218", label: "금형 온도 이탈\n12/18", kind: "event" },
    { id: "SOP-PR-007", label: "SOP-PR-007\n4.2항", kind: "doc" },
  ],
  edges: [
    ["EQ-M03", "PR-20", "수행 공정"],
    ["PR-20", "P1", "소속"],
    ["WO-8812", "EQ-M03", "배정 설비"],
    ["WO-8820", "EQ-M03", "배정 설비"],
    ["WO-8812", "L-0412-07", "생산 LOT"],
    ["WO-8820", "L-0413-02", "생산 LOT"],
    ["EV-1216", "EQ-M03", "대상"],
    ["EV-1218", "EQ-M03", "대상"],
    ["EV-1216", "SOP-PR-007", "근거 조항"],
  ] as [string, string, string][],
};

export const GENEALOGY = {
  id: "L-0412-07",
  label: "완제품 LOT",
  children: [
    { id: "L-0410-11", label: "반제품 · 사출품", children: [{ id: "R-PP-2211", label: "원자재 · PP 수지" }, { id: "R-MB-0907", label: "원자재 · 마스터배치" }] },
    { id: "L-0411-03", label: "반제품 · 인서트", children: [{ id: "R-ST-1502", label: "원자재 · 강판" }] },
  ],
};

// 추론 사건
export type EventRow = { id: string; kind: string; rule: string; when: string; subject: string; severity: "높음" | "보통" | "낮음"; value: string; clause: string };

export const EVENT_KINDS = [
  { id: "temp", label: "금형 온도 이탈", count: 12, color: "#f43f5e" },
  { id: "quality", label: "품질 이탈", count: 9, color: "#f59e0b" },
  { id: "delivery", label: "납기 리스크", count: 6, color: "#6366f1" },
  { id: "maint", label: "정비 지연", count: 4, color: "#06b6d4" },
];

export const EVENT_DAYS = ["12/14", "12/15", "12/16", "12/17", "12/18", "12/19", "12/20"];
export const EVENT_SERIES: Record<string, number[]> = {
  temp: [0, 1, 4, 1, 5, 1, 0],
  quality: [1, 0, 2, 3, 2, 1, 0],
  delivery: [0, 1, 1, 0, 2, 1, 1],
  maint: [1, 0, 0, 1, 0, 1, 1],
};

export const EVENTS: EventRow[] = [
  { id: "EV-1218-03", kind: "금형 온도 이탈", rule: "R-031", when: "12/18 14:32", subject: "EQ-M03", severity: "높음", value: "금형 온도 247℃ (기준 230±5℃)", clause: "SOP-PR-007 4.2항" },
  { id: "EV-1218-01", kind: "품질 이탈", rule: "R-044", when: "12/18 16:05", subject: "L-0413-02", severity: "높음", value: "치수 불량률 6.1% (한계 2%)", clause: "SOP-QM-012 3.1항" },
  { id: "EV-1217-02", kind: "납기 리스크", rule: "R-072", when: "12/17 09:00", subject: "SO-5531 / 10", severity: "보통", value: "잔량 1,200 · 여유 1.5일", clause: "SOP-SC-003 2.4항" },
  { id: "EV-1216-04", kind: "금형 온도 이탈", rule: "R-031", when: "12/16 09:10", subject: "EQ-M03", severity: "높음", value: "금형 온도 244℃ (기준 230±5℃)", clause: "SOP-PR-007 4.2항" },
  { id: "EV-1215-01", kind: "정비 지연", rule: "R-058", when: "12/15 08:00", subject: "EQ-N03", severity: "낮음", value: "예방정비 주기 초과 3일", clause: "SOP-MT-002 5.1항" },
];

export const CHAIN = [
  { id: "EV-1218-03", label: "금형 온도 이탈", rule: "R-031", note: "EQ-M03 · 12/18 14:32" },
  { id: "EV-1218-01", label: "품질 이탈(치수)", rule: "R-044", note: "L-0413-02 · 같은 설비·2시간 이내" },
  { id: "EV-1219-02", label: "납기 리스크", rule: "R-072", note: "SO-5531/10 · 불량 재작업 반영" },
];

// KPI
export type Kpi = { id: string; name: string; unit: string; value: number; target: number; better: "up" | "down"; trend: number[] };
export const KPIS: Kpi[] = [
  { id: "oee", name: "설비종합효율(OEE)", unit: "%", value: 71.4, target: 85, better: "up", trend: [84, 83, 85, 82, 79, 76, 71.4] },
  { id: "yield", name: "공정 수율", unit: "%", value: 96.2, target: 98, better: "up", trend: [97.8, 97.5, 97.9, 97.1, 96.8, 96.5, 96.2] },
  { id: "otd", name: "납기 준수율", unit: "%", value: 94.1, target: 95, better: "up", trend: [96, 95.5, 95.8, 95.1, 94.7, 94.4, 94.1] },
  { id: "ppm", name: "고객 불량(PPM)", unit: "ppm", value: 182, target: 150, better: "down", trend: [140, 150, 138, 160, 171, 175, 182] },
  { id: "mttr", name: "평균 수리 시간(MTTR)", unit: "분", value: 58, target: 60, better: "down", trend: [66, 64, 61, 63, 60, 59, 58] },
  { id: "inv", name: "재고 회전일", unit: "일", value: 12.4, target: 14, better: "down", trend: [15, 14.6, 14.1, 13.5, 13.2, 12.8, 12.4] },
];
export const KPI_WEEKS = ["W45", "W46", "W47", "W48", "W49", "W50", "W51"];
export const OEE_BREAKDOWN = [
  { name: "EQ-M01", avail: 91, perf: 95, qual: 99 },
  { name: "EQ-M02", avail: 89, perf: 94, qual: 98 },
  { name: "EQ-M03", avail: 64, perf: 92, qual: 86 },
  { name: "EQ-M05", avail: 88, perf: 93, qual: 98 },
];
