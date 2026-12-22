import { useState, type ReactNode } from 'react';
import { Check, Copy } from 'lucide-react';
import { copyText } from '../../lib/utils';

interface MarkdownProps {
  text: string;
  className?: string;
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*|\[[^\]\n]+\]\((?:https?:\/\/)[^)\s]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) nodes.push(text.slice(lastIndex, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${index}`;
    if (token.startsWith('**') && token.endsWith('**')) {
      nodes.push(
        <strong key={key} className="font-semibold text-ink">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(
        <code
          key={key}
          className="rounded-[5px] border border-hairline bg-code px-1 py-px font-mono text-[0.9em] text-accent-ink"
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith('[')) {
      const linkMatch = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
      if (linkMatch) {
        nodes.push(
          <a
            key={key}
            href={linkMatch[2]}
            onClick={(event) => {
              event.preventDefault();
              void window.studio?.openExternal?.(linkMatch[2]);
            }}
            className="text-accent-soft underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            {linkMatch[1]}
          </a>,
        );
      } else {
        nodes.push(token);
      }
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(
        <em key={key} className="text-ink-2">
          {token.slice(1, -1)}
        </em>,
      );
    } else {
      nodes.push(token);
    }
    lastIndex = match.index + token.length;
    index += 1;
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="my-2 overflow-hidden rounded-xl border border-hairline bg-code">
      <div className="flex h-8 items-center justify-between border-b border-hairline px-3">
        <span className="font-mono text-[10.5px] uppercase tracking-wider text-ink-3">{lang || 'code'}</span>
        <button
          type="button"
          onClick={() => {
            void copyText(code).then((ok) => {
              if (!ok) return;
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1500);
            });
          }}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-ink-3 transition-colors hover:bg-hover hover:text-ink"
        >
          {copied ? <Check size={12} className="text-ok" /> : <Copy size={12} />}
          {copied ? '已复制' : '复制'}
        </button>
      </div>
      <pre className="max-h-[320px] overflow-auto p-3 font-mono text-[11.5px] leading-[1.65] text-ink/90">
        <code>{code}</code>
      </pre>
    </div>
  );
}

function isBlockStarter(line: string): boolean {
  return (
    /^\s*```/.test(line) ||
    /^#{1,4}\s+/.test(line) ||
    /^\s*[-*•]\s+/.test(line) ||
    /^\s*\d+[.)]\s+/.test(line) ||
    /^\s*>\s?/.test(line) ||
    /^\s*(---|\*\*\*|___)\s*$/.test(line)
  );
}

export function Markdown({ text, className }: MarkdownProps) {
  const blocks: ReactNode[] = [];
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i += 1;
      continue;
    }

    const fence = /^\s*```(\S*)\s*$/.exec(line);
    if (fence) {
      const lang = fence[1] ?? '';
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        code.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      blocks.push(<CodeBlock key={`k${key++}`} lang={lang} code={code.join('\n')} />);
      continue;
    }

    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const cls =
        level <= 2
          ? 'text-[15px] font-semibold'
          : level === 3
            ? 'text-[14px] font-semibold'
            : 'text-[13px] font-semibold';
      const prefix = `h${key}`;
      key += 1;
      blocks.push(
        <div key={`k${key++}`} className={`mb-1.5 mt-3 text-ink first:mt-0 ${cls}`}>
          {renderInline(heading[2], prefix)}
        </div>,
      );
      i += 1;
      continue;
    }

    if (/^\s*(---|\*\*\*|___)\s*$/.test(line)) {
      blocks.push(<hr key={`k${key++}`} className="my-3 border-hairline" />);
      i += 1;
      continue;
    }

    if (/^\s*[-*•]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*•]\s+/, ''));
        i += 1;
      }
      const prefix = `ul${key}`;
      key += 1;
      blocks.push(
        <ul key={`k${key++}`} className="my-1.5 space-y-1 pl-4">
          {items.map((item, idx) => (
            <li
              key={idx}
              className="relative list-none before:absolute before:-left-3.5 before:top-[0.62em] before:h-1 before:w-1 before:rounded-full before:bg-ink-3"
            >
              {renderInline(item, `${prefix}-${idx}`)}
            </li>
          ))}
        </ul>,
      );
      continue;
    }

    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+[.)]\s+/, ''));
        i += 1;
      }
      const prefix = `ol${key}`;
      key += 1;
      blocks.push(
        <ol key={`k${key++}`} className="my-1.5 list-decimal space-y-1 pl-5 marker:text-[11.5px] marker:text-ink-3">
          {items.map((item, idx) => (
            <li key={idx} className="pl-0.5">
              {renderInline(item, `${prefix}-${idx}`)}
            </li>
          ))}
        </ol>,
      );
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      const prefix = `q${key}`;
      key += 1;
      blocks.push(
        <blockquote key={`k${key++}`} className="my-2 border-l-2 border-accent/50 pl-3 text-ink-2">
          {renderInline(quote.join('\n'), prefix)}
        </blockquote>,
      );
      continue;
    }

    const paragraph: string[] = [line];
    i += 1;
    while (i < lines.length && lines[i].trim() && !isBlockStarter(lines[i])) {
      paragraph.push(lines[i]);
      i += 1;
    }
    const prefix = `p${key}`;
    key += 1;
    blocks.push(
      <p key={`k${key++}`} className="my-1.5 whitespace-pre-wrap break-words first:mt-0 last:mb-0">
        {renderInline(paragraph.join('\n'), prefix)}
      </p>,
    );
  }

  return <div className={className}>{blocks}</div>;
}
