import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

// '준비 중' 안내 — 관리 역할에게는 개발 단계 번호까지
export function soonTip(phase?: string) {
  return phase ? `개발 단계 ${phase}에서 구현 예정` : "다음 단계에서 구현 예정입니다";
}

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
