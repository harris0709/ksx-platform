import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "./ui/button";

export function useTheme() {
  const [dark, setDark] = useState(() => {
    try {
      const v = localStorage.getItem("theme");
      return v ? v === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch {
      return false;
    }
  });
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try {
      localStorage.setItem("theme", dark ? "dark" : "light");
    } catch {
      /* 저장소를 못 쓰는 환경 — 테마만 이번 화면에 */
    }
  }, [dark]);
  return { dark, setDark };
}

export function ThemeToggle() {
  const { dark, setDark } = useTheme();
  return (
    <Button variant="ghost" size="icon" aria-label="테마 바꾸기" onClick={() => setDark(!dark)}>
      {dark ? <Sun /> : <Moon />}
    </Button>
  );
}
