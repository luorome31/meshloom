import type { ReactElement, ReactNode } from 'react';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';

export const TooltipProvider = TooltipPrimitive.Provider;

interface TipProps {
  label?: ReactNode;
  side?: 'top' | 'right' | 'bottom' | 'left';
  delay?: number;
  children: ReactElement;
}

export function Tip({ label, side = 'bottom', delay = 350, children }: TipProps) {
  if (!label) return children;
  return (
    <TooltipPrimitive.Root delayDuration={delay}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          side={side}
          sideOffset={6}
          collisionPadding={8}
          className="z-[95] max-w-[260px] rounded-md border border-hairline bg-card px-2 py-1 text-[11px] leading-snug text-ink shadow-[0_10px_30px_-10px_rgba(0,0,0,0.65)] animate-scale-in"
        >
          {label}
          <TooltipPrimitive.Arrow className="fill-card" width={9} height={4} />
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}
