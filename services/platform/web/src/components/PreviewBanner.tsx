import { Eye } from "lucide-react";

// 시안 표시 — 예시 데이터로 그린 화면(P2 구현 전 확인용)
export function PreviewBanner({ note }: { note?: string }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2 text-xs text-amber-700 dark:text-amber-300">
      <Eye className="size-4 shrink-0" />
      <span className="font-semibold">화면 시안</span>
      <span className="text-amber-700/80 dark:text-amber-300/80">예시 데이터입니다. {note}</span>
    </div>
  );
}
