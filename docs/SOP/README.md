# 업무 운영 매뉴얼 Word 참조본

산업 표준 업무 운영 매뉴얼과 IMPIX 매뉴얼을 사람이 읽고 배포하기 좋게 Word(.docx)로 옮긴 **사본**입니다. 원본은 마크다운이며, 플랫폼(S8 문서 색인·S7 규칙·S9 답변 근거)은 원본만 읽습니다.

| 위치 | 내용 | 원본 |
|---|---|---|
| `산업표준SOP_전체.docx` | 산업 표준 업무 운영 매뉴얼 36건 한 권(사용법 + 목차, 〔권장값〕 표시) | `standards/sop/` |
| `산업표준SOP/STD-*.docx` | 표준 매뉴얼 문서별(문서 정보 + 회사가 정할 기준 + 9절 + 작성·보완 가이드) | `standards/sop/STD-*.md` |
| `IMPIX_SOP_전체.docx` | IMPIX 현행 매뉴얼 36건 한 권(목차) | `mapping/impix/sop/` |
| `IMPIX_SOP_연결표.xlsx` | **SOP 연결표** — ① 문서 대응 ② 업무 용어 대조 ③ 회사 기준값 ④ 연결 개체. 현업은 노란 칸(확인·의견)만 채워 돌려줌 → S1·S2 승인 근거 | `mapping/impix/sop_links.yaml`, `sop_values.yaml` |
| `IMPIX_SOP/SOP-*_vN.docx` | IMPIX 현행 매뉴얼 문서별(문서관리 정보 + 본문, 폐기 판 제외) | `mapping/impix/sop/SOP-*.md` |

- **고치는 곳은 원본**입니다. 매뉴얼을 개정하면 마크다운(보유 문서) 또는 작성 값 파일(`mapping/impix/sop_values.yaml`, 참조 작성 문서)을 고치고 다시 만듭니다:
  `PYTHONPATH=tools/sopkit python -m sopkit word --company mapping/impix` (pandoc 필요)
- 연결표 Excel은 `PYTHONPATH=tools/sopkit python -m sopkit links --company mapping/impix`로 만듭니다. 돌려받은 의견은 원본 YAML에 반영하고 다시 만듭니다.
- 목차는 Word에서 열 때 "필드 업데이트"를 하면 채워집니다.
- 신규 기업은 `산업표준SOP_전체.docx`를 받아, 가진 매뉴얼은 보완하고 없는 매뉴얼은 참조해 작성합니다(`standards/sop/README.md` 컨설턴트 적용 가이드). Word에는 데이터 연결 정보가 들어가지 않습니다.
