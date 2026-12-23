import ReactECharts from "echarts-for-react";
import type { EChartsOption } from "echarts";
import { useEffect, useState } from "react";

// ECharts — 테마(밝은/어두운)에 맞춰 글자·선 색을 바꾼다
function useDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    const o = new MutationObserver(() => setDark(document.documentElement.classList.contains("dark")));
    o.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => o.disconnect();
  }, []);
  return dark;
}

export function Chart({ option, height = 260 }: { option: EChartsOption; height?: number }) {
  const dark = useDark();
  const fg = dark ? "#8b95ad" : "#64748b";
  const grid = dark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.07)";
  const base: EChartsOption = {
    backgroundColor: "transparent",
    textStyle: { fontFamily: "Pretendard Variable, Pretendard, sans-serif", color: fg },
    grid: { left: 36, right: 12, top: 24, bottom: 28, containLabel: false },
    tooltip: { trigger: "axis", backgroundColor: dark ? "#111827" : "#fff", borderColor: grid, textStyle: { color: dark ? "#e5e9f5" : "#0f172a" } },
    xAxis: { axisLine: { lineStyle: { color: grid } }, axisTick: { show: false }, axisLabel: { color: fg } },
    yAxis: { splitLine: { lineStyle: { color: grid } }, axisLabel: { color: fg } },
  };
  return <ReactECharts option={{ ...base, ...option }} style={{ height }} notMerge opts={{ renderer: "svg" }} />;
}
