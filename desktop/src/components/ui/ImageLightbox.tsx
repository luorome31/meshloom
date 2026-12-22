import * as Dialog from '@radix-ui/react-dialog';
import { ExternalLink, X } from 'lucide-react';
import { Tip } from './Tooltip';

interface ImageLightboxProps {
  src: string | null | undefined;
  alt?: string;
  title?: string;
  onClose: () => void;
}

export function ImageLightbox({ src, alt = '预览', title, onClose }: ImageLightboxProps) {
  const open = Boolean(src);
  return (
    <Dialog.Root open={open} onOpenChange={(next) => (!next ? onClose() : undefined)}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-overlay fixed inset-0 z-[110] bg-scrim backdrop-blur-md" />
        <Dialog.Content
          aria-describedby={undefined}
          className="studio-dialog fixed left-1/2 top-1/2 z-[111] w-[min(920px,92vw)] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-2xl border border-hairline bg-card shadow-[0_40px_120px_-24px_rgba(0,0,0,0.85)]"
        >
          <div className="flex h-11 items-center justify-between gap-3 border-b border-hairline px-4">
            <Dialog.Title className="truncate text-[12.5px] font-medium text-ink">
              {title ?? '视觉快照'}
            </Dialog.Title>
            <div className="flex items-center gap-1">
              {src && /^https?:\/\//i.test(src) ? (
                <Tip label="在浏览器打开">
                  <button
                    type="button"
                    aria-label="在浏览器打开"
                    onClick={() => void window.studio?.openExternal?.(src)}
                    className="inline-flex h-7 w-7 items-center justify-center rounded-md text-ink-2 transition-colors hover:bg-hover hover:text-ink"
                  >
                    <ExternalLink size={14} />
                  </button>
                </Tip>
              ) : null}
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label="关闭"
                  className="inline-flex h-7 w-7 items-center justify-center rounded-md text-ink-2 transition-colors hover:bg-hover hover:text-ink"
                >
                  <X size={15} />
                </button>
              </Dialog.Close>
            </div>
          </div>
          <div className="flex max-h-[78vh] items-center justify-center overflow-auto bg-[#06070a] p-3">
            {src ? (
              <img src={src} alt={alt} className="max-h-[72vh] w-auto max-w-full rounded-lg object-contain" />
            ) : null}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
