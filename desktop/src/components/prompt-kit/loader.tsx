/**
 * Prompt Kit — Loader
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: restrained DotsLoader / PulseDotLoader / TextDotsLoader tuned to Studio tokens,
 * reduced-motion safe, and no Next.js directives.
 */
import type { HTMLAttributes } from 'react';
import { cn } from '../../lib/utils';

export type LoaderSize = 'sm' | 'md' | 'lg';

const DOT_SIZES: Record<LoaderSize, string> = {
  sm: 'h-1 w-1',
  md: 'h-1.5 w-1.5',
  lg: 'h-2 w-2',
};

const ROW_HEIGHTS: Record<LoaderSize, string> = {
  sm: 'h-3.5',
  md: 'h-4',
  lg: 'h-5',
};

export type DotsLoaderProps = HTMLAttributes<HTMLSpanElement> & { size?: LoaderSize };

export function DotsLoader({ className, size = 'md', ...props }: DotsLoaderProps) {
  return (
    <span
      role="status"
      aria-label="Loading"
      className={cn('inline-flex items-center gap-1 text-ink-3', ROW_HEIGHTS[size], className)}
      {...props}
    >
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className={cn(
            'inline-block animate-bounce-dots rounded-full bg-current motion-reduce:animate-none',
            DOT_SIZES[size],
          )}
          style={{ animationDelay: `${i * 160}ms` }}
        />
      ))}
    </span>
  );
}

export type PulseDotLoaderProps = HTMLAttributes<HTMLSpanElement> & { size?: LoaderSize };

export function PulseDotLoader({ className, size = 'md', ...props }: PulseDotLoaderProps) {
  const box = size === 'sm' ? 'h-2 w-2' : size === 'lg' ? 'h-3 w-3' : 'h-2.5 w-2.5';
  const dot = size === 'sm' ? 'h-1.5 w-1.5' : size === 'lg' ? 'h-2.5 w-2.5' : 'h-2 w-2';

  return (
    <span
      role="status"
      aria-label="Loading"
      className={cn('relative inline-flex shrink-0 items-center justify-center text-accent-soft', box, className)}
      {...props}
    >
      <span className={cn('inline-block animate-pulse-dot rounded-full bg-current motion-reduce:animate-none', dot)} />
    </span>
  );
}

export type TextDotsLoaderProps = HTMLAttributes<HTMLSpanElement> & {
  size?: LoaderSize;
  text?: string;
};

export function TextDotsLoader({ className, size = 'md', text = 'Thinking', ...props }: TextDotsLoaderProps) {
  const textSize = size === 'sm' ? 'text-[11px]' : size === 'lg' ? 'text-[13px]' : 'text-[12px]';

  return (
    <span
      role="status"
      className={cn('inline-flex items-baseline text-ink-2', textSize, className)}
      {...props}
    >
      <span>{text}</span>
      <span aria-hidden className="inline-flex">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="animate-loading-dots motion-reduce:animate-none"
            style={{ animationDelay: `${0.2 + i * 0.2}s` }}
          >
            .
          </span>
        ))}
      </span>
    </span>
  );
}

export type LoaderProps = HTMLAttributes<HTMLSpanElement> & {
  variant?: 'dots' | 'pulse-dot' | 'text-dots';
  size?: LoaderSize;
  text?: string;
};

export function Loader({ variant = 'dots', size = 'md', text, className, ...props }: LoaderProps) {
  if (variant === 'pulse-dot') return <PulseDotLoader size={size} className={className} {...props} />;
  if (variant === 'text-dots') return <TextDotsLoader size={size} text={text} className={className} {...props} />;
  return <DotsLoader size={size} className={className} {...props} />;
}
