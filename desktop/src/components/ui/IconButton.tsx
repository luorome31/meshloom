import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/utils';
import { Tip } from './Tooltip';

interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children'> {
  icon: ReactNode;
  label: string;
  tooltip?: string;
  tooltipSide?: 'top' | 'right' | 'bottom' | 'left';
  active?: boolean;
  size?: 'xs' | 'sm' | 'md';
  variant?: 'ghost' | 'outline';
}

const SIZES: Record<NonNullable<IconButtonProps['size']>, string> = {
  xs: 'h-6 w-6 rounded-md',
  sm: 'h-7 w-7 rounded-md',
  md: 'h-8 w-8 rounded-lg',
};

export function IconButton({
  icon,
  label,
  tooltip,
  tooltipSide = 'bottom',
  active = false,
  size = 'sm',
  variant = 'ghost',
  className,
  ...rest
}: IconButtonProps) {
  const button = (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active || undefined}
      className={cn(
        'inline-flex shrink-0 items-center justify-center transition-colors duration-150 disabled:pointer-events-none disabled:opacity-35',
        SIZES[size],
        variant === 'outline'
          ? 'border border-hairline bg-card text-ink-2 hover:border-hairline-strong hover:text-ink'
          : 'text-ink-2 hover:bg-hover hover:text-ink',
        active && 'bg-active text-ink',
        className,
      )}
      {...rest}
    >
      {icon}
    </button>
  );
  return <Tip label={tooltip ?? label} side={tooltipSide}>{button}</Tip>;
}
