import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium", {
  variants: {
    tone: {
      neutral: "bg-muted text-muted-fg",
      brand: "bg-brand-500/12 text-brand-600 dark:text-brand-400",
      ok: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
      warn: "bg-amber-500/12 text-amber-600 dark:text-amber-400",
      bad: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}
