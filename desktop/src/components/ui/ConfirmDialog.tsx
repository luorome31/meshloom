import { useState, type ReactNode } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { Loader2, X } from 'lucide-react';
import { cn } from '../../lib/utils';
import { btnBase, btnDanger, btnPrimary, btnSecondary, btnSize } from '../../lib/styles';

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  onConfirm: () => void | Promise<void>;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = '确认',
  cancelLabel = '取消',
  danger = false,
  onConfirm,
}: ConfirmDialogProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConfirm = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={(next) => (!busy ? onOpenChange(next) : undefined)}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-overlay fixed inset-0 z-[100] bg-scrim backdrop-blur-[3px]" />
        <Dialog.Content className="studio-dialog fixed left-1/2 top-1/2 z-[101] w-[400px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-hairline bg-card p-5 shadow-[0_30px_80px_-20px_rgba(0,0,0,0.75)]">
          <div className="flex items-start justify-between gap-3">
            <Dialog.Title className="text-[14px] font-semibold tracking-tight text-ink">{title}</Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="关闭"
                className="-mr-1 -mt-1 inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
              >
                <X size={14} />
              </button>
            </Dialog.Close>
          </div>
          {description ? (
            <Dialog.Description className="mt-2 text-[12.5px] leading-relaxed text-ink-2">
              {description}
            </Dialog.Description>
          ) : null}
          {error ? <div className="mt-2.5 text-[11.5px] leading-relaxed text-danger">{error}</div> : null}
          <div className="mt-5 flex items-center justify-end gap-2">
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={busy}
                className={cn(btnBase, btnSecondary, btnSize.sm)}
              >
                {cancelLabel}
              </button>
            </Dialog.Close>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleConfirm()}
              className={cn(btnBase, danger ? btnDanger : btnPrimary, btnSize.sm)}
            >
              {busy ? <Loader2 size={13} className="animate-spin" /> : null}
              {confirmLabel}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
