"""받아쓰기 엔진 — Whisper(faster-whisper)와 모의 엔진. 설계안 12절, 결정 #129·#130.

  KSX_STT_ENGINE   whisper | mock                         기본 whisper
  KSX_STT_MODEL    Whisper 모델 이름·경로(한국어 미세조정본은 평가 세트로 골라 여기에)   기본 large-v3-turbo
  KSX_STT_DEVICE   auto | cpu | cuda                       기본 auto(GPU가 있으면 cuda)
  KSX_STT_COMPUTE  계산 정밀도                              기본 cuda float16 · cpu int8
  KSX_STT_BEAM     빔 크기(1~5, 평가 세트로 정함)            기본 1(가장 빠름)
  KSX_STT_TERMS    기업 용어 파일(한 줄에 하나, # 주석) — 인식 보정과 코드 후보. 기업 값은 mapping/<기업>/에만(G1)
                   "문장: …" 줄은 앞말(initial prompt)로 그대로 — 한국어 문장 안에 코드를 넣어 두면 한국어로 받아쓰며 코드도 맞춘다.
                   코드 모양(영문+숫자) 줄은 코드 목록 — 받아쓴 코드가 목록에 없으면 비슷한 코드를 후보로 돌려준다(자동 치환 없음).
  KSX_STT_HOTWORDS 1이면 용어를 hotwords로도(코드가 많으면 영문으로 끌려가 기본 끔)   기본 0
  KSX_STT_THREADS  CPU 스레드                                기본 CPU 개수
  KSX_STT_MAX_S    1회 최대 길이(초)                         기본 60
  KSX_STT_MOCK_TEXT  모의 엔진이 돌려줄 글                   기본 "모의 받아쓰기입니다"

음성은 메모리에서만 다루고 저장하지 않는다(12.5).
"""
from __future__ import annotations

import io
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

SR = 16000


class AudioError(ValueError):
    pass


def decode(audio: bytes):
    """아무 형식(webm·ogg·wav·m4a…) → 16kHz 모노 float32. PyAV로 직접 — faster-whisper decode_audio는 PyAV 판에 따라 깨진다(CI 확인)."""
    import av
    import numpy as np

    out = []
    with av.open(io.BytesIO(audio), mode="r") as c:
        if not c.streams.audio:
            raise AudioError("음성 트랙이 없습니다")
        rs = av.AudioResampler(format="s16", layout="mono", rate=SR)
        for frame in c.decode(c.streams.audio[0]):
            out += [f.to_ndarray().reshape(-1) for f in rs.resample(frame)]
        out += [f.to_ndarray().reshape(-1) for f in rs.resample(None)]
    if not out:
        return np.zeros(0, dtype="float32")
    return (np.concatenate(out).astype("float32") / 32768.0)


CODE_RE = re.compile(r"[A-Za-z]{1,5}(?:-|\s(?=\d))?[A-Za-z0-9-]*\d[A-Za-z0-9-]*(?:\s[A-Za-z0-9]{1,2}(?![A-Za-z0-9]))?")   # 끝의 짧은 덩이(H261003 A1)까지


def is_code(t: str) -> bool:
    return bool(re.search(r"[A-Za-z]", t) and re.search(r"\d", t)) and " " not in t


def _key(t: str) -> str:
    return re.sub(r"[-\s]", "", t).upper()


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def code_candidates(text: str, codes: list[str], top: int = 3) -> list[dict]:
    """받아쓴 글의 코드 모양 낱말 → 기업 코드 목록의 비슷한 코드(설계안 12.4-3). 목록에 그대로 있으면 후보 없음, 표기만 다르면(DCM 02) 그 코드 하나."""
    keyed = {_key(c): c for c in codes}
    out = []
    for m in CODE_RE.finditer(text):
        w = m.group(0).strip(" -")
        k = _key(w)
        if len(k) < 3:
            continue
        if k in keyed:
            if keyed[k] != w:
                out.append({"text": w, "options": [keyed[k]]})
            continue
        lim = 2 if len(k) <= 8 else 3
        near = sorted((_dist(k, ck), c) for ck, c in keyed.items() if ck[0] == k[0] and abs(len(ck) - len(k)) <= lim)
        opts = [c for d, c in near if d <= lim][:top]
        if opts:
            out.append({"text": w, "options": opts})
    return out


def load_terms(path: str | None) -> list[str]:
    if not path or not Path(path).is_file():
        return []
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        t = line.split("#", 1)[0].strip()
        if t and t not in out:
            out.append(t)
    return out


@dataclass
class Settings:
    engine: str = "whisper"
    model: str = "large-v3-turbo"
    device: str = "auto"
    compute: str = ""
    beam: int = 1
    terms_file: str = ""
    max_s: float = 60.0
    mock_text: str = "모의 받아쓰기입니다"
    terms: list[str] = field(default_factory=list)
    hotwords: bool = False
    threads: int = 0

    @property
    def codes(self) -> list[str]:
        return [t for t in self.terms if is_code(t)]

    @property
    def sentences(self) -> list[str]:
        return [t[3:].strip() for t in self.terms if t.startswith("문장:")]

    @property
    def words(self) -> list[str]:
        return [t for t in self.terms if not t.startswith("문장:") and not is_code(t)]

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        e = os.environ if env is None else env
        s = cls(engine=e.get("KSX_STT_ENGINE", "whisper").strip().lower() or "whisper",
                model=e.get("KSX_STT_MODEL", "large-v3-turbo").strip() or "large-v3-turbo",
                device=e.get("KSX_STT_DEVICE", "auto").strip() or "auto",
                compute=e.get("KSX_STT_COMPUTE", "").strip(),
                beam=max(1, min(5, int(e.get("KSX_STT_BEAM", "1") or 1))),
                terms_file=e.get("KSX_STT_TERMS", "").strip(),
                max_s=float(e.get("KSX_STT_MAX_S", "60") or 60),
                mock_text=e.get("KSX_STT_MOCK_TEXT", "모의 받아쓰기입니다"),
                hotwords=e.get("KSX_STT_HOTWORDS", "0") == "1",
                threads=int(e.get("KSX_STT_THREADS", "0") or 0) or (os.cpu_count() or 4))
        s.terms = load_terms(s.terms_file)
        return s


def prompt_of(s: "Settings | list[str]", limit: int = 200) -> str:
    """앞말(initial prompt) — Whisper는 앞 문맥의 말투·낱말을 따라 받아쓴다. 한국어 문장 → 한국어 낱말 순(코드 나열은 영문으로 끌고 가서 넣지 않음, PC 확인).
    길면 잘림(토큰 224개 한도)이라 글자 수로 자른다."""
    if isinstance(s, list):
        parts = s
    else:
        parts = s.sentences + ([", ".join(s.words)] if s.words else [])
    out, n = [], 0
    for t in parts:
        if n + len(t) + 1 > limit:
            if not out:
                out.append(t[:limit])
            break
        out.append(t)
        n += len(t) + 1
    return " ".join(out)


class MockEngine:
    name = "mock"

    def __init__(self, s: Settings):
        self.s = s
        self.model = "mock"
        self.device = "none"

    def transcribe(self, audio: bytes) -> dict:
        if not audio:
            raise AudioError("음성이 비어 있습니다")
        t0 = time.perf_counter()
        return {"text": self.s.mock_text, "audio_s": None, "ms": round((time.perf_counter() - t0) * 1000), "asr_ms": 0, "engine": self.name, "model": self.model,
                "device": self.device, "candidates": code_candidates(self.s.mock_text, self.s.codes)}


class WhisperEngine:
    name = "whisper"

    def __init__(self, s: Settings):
        from faster_whisper import WhisperModel  # 무거운 import는 여기서만

        self.s = s
        device = s.device
        if device == "auto":
            try:
                import ctranslate2

                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:  # noqa: BLE001
                device = "cpu"
        self.device = device
        self.compute = s.compute or ("float16" if device == "cuda" else "int8")
        self.model = s.model
        self._m = WhisperModel(s.model, device=device, compute_type=self.compute, cpu_threads=s.threads if device == "cpu" else 0)
        self._prompt = prompt_of(s)
        self._hot = (" ".join(s.words + s.codes)[:400] or None) if s.hotwords else None

    def warmup(self) -> None:
        import numpy as np

        # 첫 요청 지연(커널 적재)을 미리 — 12.3-2. 무음은 VAD가 걸러 모델이 돌지 않으므로(PC 확인: 첫 요청 13초) 잡음으로, VAD 없이.
        rng = np.random.default_rng(0)
        self._run(rng.normal(0, 0.05, SR * 2).astype("float32"), vad=False)

    def _run(self, wav, vad: bool = True):
        kw = dict(language="ko", beam_size=self.s.beam, vad_filter=vad, condition_on_previous_text=False, without_timestamps=True)
        if self._prompt:
            kw["initial_prompt"] = self._prompt
        if self._hot:
            kw["hotwords"] = self._hot
        segs, _ = self._m.transcribe(wav, **kw)
        return " ".join(x.text.strip() for x in segs).strip()

    def transcribe(self, audio: bytes) -> dict:
        if not audio:
            raise AudioError("음성이 비어 있습니다")
        t0 = time.perf_counter()
        try:
            wav = decode(audio)
        except AudioError:
            raise
        except Exception as e:  # noqa: BLE001 — 형식이 깨진 음성
            raise AudioError(f"음성을 읽을 수 없습니다({type(e).__name__})") from e
        dur = len(wav) / SR
        if dur > self.s.max_s:
            raise AudioError(f"음성이 너무 깁니다({dur:.0f}초 > {self.s.max_s:.0f}초)")
        t1 = time.perf_counter()
        text = self._run(wav) if dur >= 0.2 else ""
        t2 = time.perf_counter()
        return {"text": text, "audio_s": round(dur, 2), "ms": round((t2 - t0) * 1000), "asr_ms": round((t2 - t1) * 1000), "engine": self.name, "model": self.model,
                "device": self.device, "candidates": code_candidates(text, self.s.codes)}


def make(s: Settings):
    if s.engine == "mock":
        return MockEngine(s)
    if s.engine == "whisper":
        return WhisperEngine(s)
    raise ValueError(f"알 수 없는 엔진 {s.engine} — whisper·mock")
