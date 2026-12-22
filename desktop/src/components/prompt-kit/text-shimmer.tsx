/**
 * Prompt Kit — TextShimmer
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: tuned to Studio obsidian tokens (--text / --text-3), reduced-motion safe,
 * and stripped of Next.js "use client" directives.
 */
import type { CSSProperties, ElementType, HTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/utils';

export type TextShimmerProps = {
  as?: ElementType;
  duration?: number;
  spread?: number;
  children: ReactNode;
} & HTMLAttributes<HTMLElement>;

export function TextShimmer({
  as: Component = 'span',
  className,
  duration = 4,
  spread = 20,
  children,
  ...props
}: TextShimmerProps) {
  const dynamicSpread = Math.min(Math.max(spread, 5), 45);

  return (
    <Component
      className={cn(
        'inline-block bg-[length:200%_auto] bg-clip-text font-medium text-transparent',
        'animate-[shimmer_4s_infinite_linear] motion-reduce:animate-none',
        className,
      )}
      style={
        {
          backgroundImage: `linear-gradient(to right, var(--text-3) ${50 - dynamicSpread}%, var(--text) 50%, var(--text-3) ${50 + dynamicSpread}%)`,
          animationDuration: `${duration}s`,
        } as CSSProperties
      }
      {...props}
    >
      {children}
    </Component>
  );
}
