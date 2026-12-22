/**
 * Prompt Kit — CodeBlock
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: replaced shiki highlighting with a lightweight token-styled wrapper,
 * added a built-in language badge + 1-click copy button, and removed Next.js directives.
 */
import { Check, Copy } from 'lucide-react';
import {
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type ReactNode,
} from 'react';
import { cn, copyText } from '../../lib/utils';

export function CodeBlockGroup({ children, className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn('flex min-w-0 items-center gap-2', className)} {...props}>
      {children}
    </div>
  );
}

export function CodeBlockLanguage({ children, className, ...props }: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center rounded-md border border-hairline bg-card-2 px-1.5 py-px font-mono text-[10px] font-medium uppercase tracking-wider text-ink-3',
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}

export type CodeBlockCopyButtonProps = {
  code: string;
  className?: string;
  label?: string;
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'onClick' | 'children'>;

export function CodeBlockCopyButton({ code, className, label, ...props }: CodeBlockCopyButtonProps) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopy = () => {
    void copyText(code).then((ok) => {
      if (!ok) return;
      setCopied(true);
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      aria-label={copied ? '已复制' : '复制代码'}
      className={cn(
        'inline-flex h-6 shrink-0 items-center gap-1 rounded-md px-1.5 text-[10.5px] text-ink-3 transition-colors hover:bg-hover hover:text-ink',
        copied && 'text-ok hover:text-ok',
        className,
      )}
      {...props}
    >
      {copied ? <Check size={11.5} /> : <Copy size={11.5} />}
      <span>{copied ? '已复制' : (label ?? '复制')}</span>
    </button>
  );
}

export type CodeBlockCodeProps = {
  code: string;
  className?: string;
} & HTMLAttributes<HTMLPreElement>;

export function CodeBlockCode({ code, className, ...props }: CodeBlockCodeProps) {
  return (
    <pre
      className={cn(
        'overflow-auto p-3 font-mono text-[11.5px] leading-[1.65] text-ink/90',
        className,
      )}
      {...props}
    >
      <code>{code}</code>
    </pre>
  );
}

export type CodeBlockProps = {
  code?: string;
  language?: string;
  children?: ReactNode;
  headerExtra?: ReactNode;
  copyable?: boolean;
  className?: string;
  bodyClassName?: string;
} & Omit<HTMLAttributes<HTMLDivElement>, 'children'>;

export function CodeBlock({
  code,
  language,
  children,
  headerExtra,
  copyable = true,
  className,
  bodyClassName,
  ...props
}: CodeBlockProps) {
  const showHeader = Boolean(language || headerExtra || (copyable && code !== undefined));

  return (
    <div
      className={cn(
        'not-prose flex min-w-0 flex-col overflow-hidden rounded-xl border border-hairline bg-code',
        className,
      )}
      {...props}
    >
      {showHeader ? (
        <div className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-hairline bg-card/45 px-3">
          <CodeBlockGroup className="min-w-0">
            {language ? <CodeBlockLanguage>{language}</CodeBlockLanguage> : null}
            {headerExtra}
          </CodeBlockGroup>
          {copyable && code !== undefined ? <CodeBlockCopyButton code={code} /> : null}
        </div>
      ) : null}
      {children !== undefined ? (
        <div className={cn('min-w-0', bodyClassName)}>{children}</div>
      ) : (
        <CodeBlockCode code={code ?? ''} className={bodyClassName} />
      )}
    </div>
  );
}
