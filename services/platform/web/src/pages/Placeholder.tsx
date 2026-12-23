import { motion } from "framer-motion";
import { Hammer } from "lucide-react";
import { Icon } from "@/components/Icon";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import type { MenuItem } from "@/lib/api";
import { soonTip } from "@/lib/utils";

// 아직 구현 단계가 오지 않은 메뉴 — 무엇이 들어올지(설계안 3·9·10절)를 보여 준다.
export function Placeholder({ item }: { item: MenuItem }) {
  return (
    <Card className="relative overflow-hidden p-10 text-center">
      <div className="grid-dots absolute inset-0 opacity-60" />
      <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="relative mx-auto flex max-w-lg flex-col items-center gap-4">
        <span className="flex size-16 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-accent-500 text-white shadow-lg shadow-brand-500/30">
          <Icon name={item.icon} className="size-8" />
        </span>
        <div className="text-2xl font-bold">{item.label}</div>
        <p className="text-muted-fg">{item.description}</p>
        <Badge tone="warn" className="gap-1.5">
          <Hammer className="size-3.5" /> 준비 중 · {soonTip(item.phase)}
        </Badge>
      </motion.div>
    </Card>
  );
}
