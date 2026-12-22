/**
 * Prompt Kit — PromptSuggestion
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: hairline pill styling tuned to Studio tokens, simplified highlight rendering,
 * and no class-variance-authority / Next.js dependencies.
 */
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/utils';

export type PromptSuggestionProps = {
  children: ReactNode;
  className?: string;
  highlight?: string;
} & ButtonHTMLAttributes<HTMLButtonElement>;

function renderHighlighted(children: ReactNode, highlight?: string): ReactNode {
  if (typeof children !== 'string' || !highlight || !highlight.trim()) return children;
  const needle = highlight.trim();
  const index = children.toLowerCase().indexOf(needle.toLowerCase());
  if (index === -1) return children;
  const before = children.slice(0, index);
  const match = children.slice(index, index + needle.length);
  const after = children.slice(index + needle.length);
  return (
    <>
      {before}
      <span className="font-medium text-accent-ink">{match}</span>
      {after}
    </>
  );
}

export function PromptSuggestion({
  children,
  className,
  highlight,
  type = 'button',
  ...props
}: PromptSuggestionProps) {
  return (
    <button
      type={type}
      className={cn(
        'group inline-flex max-w-full items-center gap-1.5 rounded-full border border-hairline bg-card/70 px-2.5 py-1 text-left text-[11.5px] leading-4 text-ink-2',
        'transition-all duration-150 hover:border-hairline-strong hover:bg-card-2 hover:text-ink',
        'active:scale-[0.98] disabled:pointer-events-none disabled:opacity-45',
        className,
      )}
      {...props}
    >
      {renderHighlighted(children, highlight)}
    </button>
  );
}
