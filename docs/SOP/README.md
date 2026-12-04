# SOP Word 참조본

산업 표준 SOP와 IMPIX 적용본을 사람이 읽고 배포하기 좋게 Word(.docx)로 옮긴 **사본**입니다. 원본은 마크다운이며, 플랫폼(S8 문서 색인·S7 규칙·S9 답변 근거)은 원본만 읽습니다.

| 위치 | 내용 | 원본 |
|---|---|---|
| `산업표준SOP_전체.docx` | 산업 표준 SOP 36건 한 권(체계 안내 + 목차) | `standards/sop/` |
| `산업표준SOP/STD-*.docx` | 산업 표준 SOP 문서별(머리말 표 + 파라미터 권장값 + 7절) | `standards/sop/STD-*.md` |
| `IMPIX_SOP_전체.docx` | IMPIX 현행 SOP 36건 한 권(목차) | `mapping/impix/sop/` |
| `IMPIX_SOP/SOP-*_vN.docx` | IMPIX 현행 SOP 문서별(폐기 판 제외) | `mapping/impix/sop/SOP-*.md` |

- **고치는 곳은 원본**입니다. SOP를 개정하면 마크다운(사내 작성본) 또는 값 파일(`mapping/impix/sop_values.yaml`, 생성본)을 고치고 다시 만듭니다:
  `PYTHONPATH=tools/sopkit python -m sopkit word --company mapping/impix` (pandoc 필요)
- 목차는 Word에서 열 때 "필드 업데이트"를 하면 채워집니다.
- 신규 기업은 `산업표준SOP_전체.docx`를 받아 자기 SOP를 작성·대응시키는 기준으로 씁니다(`standards/sop/README.md` 기업 적용 방법).
