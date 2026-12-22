import { AnimatePresence, motion } from 'motion/react';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';
import type { ToastItem } from '../../types';

interface ToastsProps {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}

export function Toasts({ toasts, onDismiss }: ToastsProps) {
  return (
    <div className="pointer-events-none fixed right-4 top-14 z-[120] flex flex-col items-end gap-2">
      <AnimatePresence initial={false}>
        {toasts.map((toast) => {
          const tone =
            toast.kind === 'error'
              ? 'text-danger'
              : toast.kind === 'success'
                ? 'text-ok'
                : 'text-accent-soft';
          const Icon = toast.kind === 'error' ? AlertCircle : toast.kind === 'success' ? CheckCircle2 : Info;
          return (
            <motion.div
              key={toast.id}
              layout
              initial={{ opacity: 0, y: -8, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -6, scale: 0.97 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
              className="pointer-events-auto flex max-w-[min(420px,calc(100vw-2rem))] items-center gap-2 rounded-xl border border-hairline bg-card/95 py-2 pl-3 pr-2 text-[12px] text-ink shadow-[0_16px_44px_-14px_rgba(0,0,0,0.7)] backdrop-blur-md"
            >
              <Icon size={14} className={`shrink-0 ${tone}`} />
              <span className="leading-snug">{toast.message}</span>
              <button
                type="button"
                aria-label="关闭提示"
                onClick={() => onDismiss(toast.id)}
                className="ml-1 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
              >
                <X size={12} />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
