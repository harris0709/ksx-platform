"""STT 평가 — 엔진·모델·설정을 우리 질문으로 비교한다(설계안 12.1, 결정 #130).

  python -m ksxstt eval --set mapping/<기업>/stt_eval --url http://localhost:8095 [--key …] [--out docs/STT_평가_<이름>.md]

평가 세트 폴더:
  sentences.yaml        sentences: [{id, text, codes: [설비·LOT·품목 코드…]}]
  audio/<화자-환경>/<id>.(wav|webm|ogg|m4a|mp3)   예: audio/s1-office/q001.wav, audio/s2-floor/q001.webm

지표: CER(글자 오류율 — 띄어쓰기·문장부호 빼고), 코드 정확도(코드가 받아쓴 글에 그대로 있는지 — 띄어쓰기·하이픈 무시),
      지연(요청~응답, ms) p50·p95. 합격: CER ≤ 5% · 코드 ≥ 95% · p50 ≤ 800ms · p95 ≤ 1500ms.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

import yaml

AUDIO_EXT = (".wav", ".webm", ".ogg", ".m4a", ".mp3", ".flac")
TARGET = {"cer": 0.05, "code": 0.95, "p50": 800, "p95": 1500}


def norm(t: str) -> str:
    return re.sub(r"[\s\.,!?·~\-_'\"“”‘’()\[\]:;]", "", t).lower()


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(ref: str, hyp: str) -> float:
    r, h = norm(ref), norm(hyp)
    return edit_distance(r, h) / max(1, len(r))


def code_hit(code: str, hyp: str) -> bool:
    return norm(code) in norm(hyp)


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo = int(k)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (k - lo)


def load_set(folder: Path) -> tuple[dict, list[tuple[str, str, Path]]]:
    meta = yaml.safe_load((folder / "sentences.yaml").read_text(encoding="utf-8")) or {}
    sents = {str(x["id"]): x for x in meta.get("sentences", [])}
    items = []
    adir = folder / "audio"
    if adir.is_dir():
        for spk in sorted(p for p in adir.iterdir() if p.is_dir()):
            for f in sorted(spk.iterdir()):
                if f.suffix.lower() in AUDIO_EXT and f.stem in sents:
                    items.append((spk.name, f.stem, f))
    return sents, items


def score(sents: dict, results: list[dict]) -> dict:
    """results: [{speaker, id, text, ms, error?}] → 지표 요약(화자별 포함)."""
    def summ(rs: list[dict]) -> dict:
        ok = [r for r in rs if not r.get("error")]
        cers = [cer(sents[r["id"]]["text"], r["text"]) for r in ok]
        codes = [(c, r) for r in ok for c in sents[r["id"]].get("codes") or []]
        hits = sum(code_hit(c, r["text"]) for c, r in codes)
        ms = [float(r["ms"]) for r in ok]
        return {"n": len(rs), "errors": len(rs) - len(ok), "cer": round(statistics.fmean(cers), 4) if cers else None,
                "code": round(hits / len(codes), 4) if codes else None, "codes": len(codes),
                "p50": round(pct(ms, 0.5)), "p95": round(pct(ms, 0.95))}
    out = summ(results)
    out["by_speaker"] = {spk: summ([r for r in results if r["speaker"] == spk]) for spk in sorted({r["speaker"] for r in results})}
    out["pass"] = {"cer": out["cer"] is not None and out["cer"] <= TARGET["cer"],
                   "code": out["code"] is None or out["code"] >= TARGET["code"],
                   "p50": out["p50"] <= TARGET["p50"], "p95": out["p95"] <= TARGET["p95"]}
    return out


def run(folder: Path, url: str, key: str = "", timeout: float = 60) -> tuple[dict, list[dict], dict]:
    import httpx

    sents, items = load_set(folder)
    if not items:
        raise SystemExit(f"녹음이 없습니다 — {folder}/audio/<화자-환경>/<id>.wav 로 넣으세요(sentences.yaml의 id)")
    hdr = {"x-stt-key": key} if key else {}
    info = {}
    results = []
    with httpx.Client(timeout=timeout) as c:
        try:
            info = c.get(f"{url}/health").json()
        except Exception:  # noqa: BLE001
            info = {}
        for spk, sid, f in items:
            t0 = time.perf_counter()
            try:
                r = c.post(f"{url}/transcribe", content=f.read_bytes(), headers=hdr)
                ms = (time.perf_counter() - t0) * 1000
                js = r.json()
                results.append({"speaker": spk, "id": sid, "text": js.get("text", ""), "ms": ms, "engine_ms": js.get("ms"),
                                "error": None if r.status_code == 200 else js.get("error", r.status_code)})
            except Exception as e:  # noqa: BLE001
                results.append({"speaker": spk, "id": sid, "text": "", "ms": 0, "error": type(e).__name__})
    return score(sents, results), results, info


def report(summary: dict, results: list[dict], sents: dict, info: dict) -> str:
    f = lambda v, p=True: "—" if v is None else (f"{v * 100:.1f}%" if p else f"{v}")  # noqa: E731
    ok = lambda b: "합격" if b else "미달"  # noqa: E731
    lines = [f"# STT 평가 — {info.get('engine', '?')} · {info.get('model', '?')} · {info.get('device', '?')}", "",
             f"녹음 {summary['n']}개(오류 {summary['errors']}) · 용어 {info.get('terms', 0)}개", "",
             "| 지표 | 결과 | 목표 | 판정 |", "|---|---|---|---|",
             f"| CER | {f(summary['cer'])} | ≤ 5% | {ok(summary['pass']['cer'])} |",
             f"| 코드 정확도({summary['codes']}개) | {f(summary['code'])} | ≥ 95% | {ok(summary['pass']['code'])} |",
             f"| 지연 p50 | {summary['p50']} ms | ≤ 800 ms | {ok(summary['pass']['p50'])} |",
             f"| 지연 p95 | {summary['p95']} ms | ≤ 1500 ms | {ok(summary['pass']['p95'])} |", "",
             "## 화자·환경별", "", "| 화자 | 녹음 | CER | 코드 | p50 | p95 |", "|---|---|---|---|---|---|"]
    for spk, s in summary["by_speaker"].items():
        lines.append(f"| {spk} | {s['n']} | {f(s['cer'])} | {f(s['code'])} | {s['p50']} | {s['p95']} |")
    lines += ["", "## 틀린 문장(CER 높은 순 20개)", "", "| 화자 | id | 정답 | 받아쓴 글 | CER |", "|---|---|---|---|---|"]
    bad = sorted((r for r in results if not r.get("error")), key=lambda r: -cer(sents[r["id"]]["text"], r["text"]))[:20]
    for r in bad:
        lines.append(f"| {r['speaker']} | {r['id']} | {sents[r['id']]['text']} | {r['text']} | {cer(sents[r['id']]['text'], r['text']) * 100:.0f}% |")
    return "\n".join(lines) + "\n"


def main(args) -> int:
    folder = Path(args.set)
    summary, results, info = run(folder, args.url.rstrip("/"), args.key or "")
    sents, _ = load_set(folder)
    md = report(summary, results, sents, info)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        Path(args.out).with_suffix(".json").write_text(json.dumps({"summary": summary, "info": info, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(md)
    return 0 if all(summary["pass"].values()) else 1
