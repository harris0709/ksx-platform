import { useEffect, useRef, useState } from "react";
import { api } from "./api";

// 음성 입력(설계안 12절, 결정 #129·#130) — 받아쓰기 후 확인: 글을 질문창에 채우기만 하고 보내지 않는다.
//   whisper·mock  녹음(webm/opus) → /api/stt → stt 서비스. 음성은 서버에 저장하지 않는다.
//   browser       Chrome·Edge Web Speech API(말하는 동안 글자) — 음성이 브라우저 공급사로 전송됨(관리 화면 안내)
//   off           마이크 버튼 없음
export type SttConfig = { engine: "whisper" | "browser" | "off" | "mock"; max_s: number; external: boolean; note: string };
export type DictState = "idle" | "rec" | "busy";
export type CodeCandidate = { text: string; options: string[] };

const BARS = 36;

type SR = { lang: string; interimResults: boolean; continuous: boolean; start(): void; stop(): void; abort(): void; onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null };

function speechCtor(): (new () => SR) | undefined {
  const w = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

const errText = (e: unknown) => {
  const m = e instanceof Error ? e.message : String(e);
  const j = m.match(/\{.*\}/);
  if (j) {
    try {
      return (JSON.parse(j[0]) as { error?: string }).error ?? m;
    } catch {
      /* 그대로 */
    }
  }
  return m;
};

export function useDictation(cfg: SttConfig | null, onText: (t: string) => void) {
  const [state, setState] = useState<DictState>("idle");
  const [levels, setLevels] = useState<number[]>(() => Array(BARS).fill(0));
  const [elapsed, setElapsed] = useState(0);
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string>();
  const [info, setInfo] = useState<string>();
  const [cands, setCands] = useState<CodeCandidate[]>([]);
  const r = useRef<{ rec?: MediaRecorder; stream?: MediaStream; ctx?: AudioContext; raf?: number; timer?: number; t0?: number; chunks: Blob[]; sr?: SR; final: string }>({ chunks: [], final: "" });
  const textRef = useRef(onText);
  textRef.current = onText;

  const cleanup = () => {
    const x = r.current;
    if (x.raf) cancelAnimationFrame(x.raf);
    if (x.timer) clearInterval(x.timer);
    x.stream?.getTracks().forEach((t) => t.stop());
    x.ctx?.close().catch(() => undefined);
    Object.assign(x, { raf: undefined, timer: undefined, stream: undefined, ctx: undefined });
    setLevels(Array(BARS).fill(0));
  };
  useEffect(() => {
    return () => {
      r.current.rec?.state === "recording" && r.current.rec.stop();
      r.current.sr?.abort();
      cleanup();
    };
  }, []);

  const tick = (maxS: number, stop: () => void) => {
    const x = r.current;
    x.t0 = performance.now();
    setElapsed(0);
    x.timer = window.setInterval(() => {
      const s = (performance.now() - (x.t0 ?? 0)) / 1000;
      setElapsed(s);
      if (s >= maxS) stop();
    }, 200);
  };

  async function startRecorder(maxS: number) {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      throw new Error("마이크는 HTTPS 주소나 localhost에서만 쓸 수 있습니다(설치 패키지 HTTPS 설정 — P8)");
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    const x = r.current;
    x.stream = stream;
    x.chunks = [];
    const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported?.(m));
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined);
    x.rec = rec;
    rec.ondataavailable = (e) => e.data.size && x.chunks.push(e.data);
    rec.onstop = () => void finishRecorder(rec.mimeType || mime || "audio/webm");
    rec.start(250);
    // 음량 파형
    const ctx = new AudioContext();
    x.ctx = ctx;
    const an = ctx.createAnalyser();
    an.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(an);
    const buf = new Uint8Array(an.fftSize);
    let last = 0;
    const loop = (t: number) => {
      x.raf = requestAnimationFrame(loop);
      if (t - last < 50) return;
      last = t;
      an.getByteTimeDomainData(buf);
      let peak = 0;
      for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
      setLevels((l) => [...l.slice(1), Math.min(1, peak / 64)]);
    };
    x.raf = requestAnimationFrame(loop);
    tick(maxS, () => rec.state === "recording" && rec.stop());
  }

  async function finishRecorder(type: string) {
    const x = r.current;
    const dur = (performance.now() - (x.t0 ?? performance.now())) / 1000;
    cleanup();
    if (dur < 0.4) {
      setState("idle");
      setInfo("너무 짧습니다 — 버튼을 누르고 말한 뒤 다시 누르세요");
      return;
    }
    setState("busy");
    const t0 = performance.now();
    try {
      const blob = new Blob(x.chunks, { type });
      const res = await api<{ text: string; ms?: number; asr_ms?: number; via?: string; candidates?: CodeCandidate[] }>("/api/stt", { method: "POST", body: blob, headers: { "Content-Type": type.split(";")[0] } });
      const wait = (performance.now() - t0) / 1000;
      if (res.text.trim()) textRef.current(res.text.trim());
      setCands(res.candidates ?? []);
      const asr = res.asr_ms !== undefined && res.asr_ms !== null ? ` (변환 ${(res.asr_ms / 1000).toFixed(1)}초)` : "";
      setInfo(res.text.trim() ? `받아쓰기 ${wait.toFixed(1)}초${asr}${res.via === "fallback" ? " · 대체 서버(CPU)" : ""} — 확인 후 보내세요` : "말소리를 찾지 못했습니다 — 다시 말해 보세요");
    } catch (e) {
      setError(errText(e));
    } finally {
      setState("idle");
    }
  }

  function startBrowser(maxS: number) {
    const C = speechCtor();
    if (!C) throw new Error("이 브라우저는 음성 인식을 지원하지 않습니다(Chrome·Edge에서 쓰세요)");
    const sr = new C();
    const x = r.current;
    x.sr = sr;
    x.final = "";
    sr.lang = "ko-KR";
    sr.interimResults = true;
    sr.continuous = true;
    sr.onresult = (e) => {
      let fin = "";
      let mid = "";
      for (let i = 0; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) fin += res[0].transcript;
        else if (i >= e.resultIndex) mid += res[0].transcript;
      }
      x.final = fin;
      setInterim((fin + " " + mid).trim());
    };
    sr.onerror = (e) => setError(e.error === "not-allowed" ? "마이크 권한이 막혀 있습니다(주소창 왼쪽 자물쇠 → 마이크 허용)" : `음성 인식 오류: ${e.error}`);
    sr.onend = () => {
      cleanup();
      const t = x.final.trim();
      if (t) textRef.current(t);
      setInterim("");
      setInfo(t ? "받아쓰기 완료 — 확인 후 보내세요" : undefined);
      setState("idle");
    };
    sr.start();
    tick(maxS, () => sr.stop());
  }

  async function toggle() {
    if (!cfg || cfg.engine === "off") return;
    if (state === "busy") return;
    if (state === "rec") {
      const x = r.current;
      if (x.rec?.state === "recording") x.rec.stop();
      x.sr?.stop();
      return;
    }
    setError(undefined);
    setInfo(undefined);
    setCands([]);
    try {
      setState("rec");
      if (cfg.engine === "browser") startBrowser(cfg.max_s);
      else await startRecorder(cfg.max_s);
    } catch (e) {
      cleanup();
      setState("idle");
      const m = errText(e);
      setError(/NotAllowed|Permission/i.test(m) ? "마이크 권한이 막혀 있습니다(주소창 왼쪽 자물쇠 → 마이크 허용)" : /NotFound/i.test(m) ? "마이크를 찾지 못했습니다" : m);
    }
  }

  return {
    state, levels, elapsed, interim, error, info, toggle, cands,
    clearInfo: () => setInfo(undefined),
    dropCand: (text: string) => setCands((c) => c.filter((x) => x.text !== text)),
    clearCands: () => setCands([]),
  };
}
