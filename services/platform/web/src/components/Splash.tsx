import { motion } from "framer-motion";
import { AlertTriangle } from "lucide-react";
import { Logo } from "./Logo";

export function Splash({ error }: { error?: string }) {
  return (
    <div className="aurora grid-dots flex h-full items-center justify-center">
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="relative z-10 flex flex-col items-center gap-4 text-center">
        <motion.div animate={error ? {} : { scale: [1, 1.06, 1] }} transition={{ repeat: Infinity, duration: 1.6 }}>
          <Logo size={52} />
        </motion.div>
        {error ? (
          <div className="glass max-w-md rounded-xl2 p-5 text-sm">
            <div className="mb-1 flex items-center justify-center gap-2 font-semibold text-rose-500">
              <AlertTriangle className="size-4" /> 연결할 수 없습니다
            </div>
            <p className="text-muted-fg">{error}</p>
          </div>
        ) : (
          <p className="text-sm text-muted-fg">불러오는 중…</p>
        )}
      </motion.div>
    </div>
  );
}
