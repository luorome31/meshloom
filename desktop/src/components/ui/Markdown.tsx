import { isValidElement, type ReactNode } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { CodeBlock } from '../prompt-kit/code-block';

interface MarkdownProps {
  text: string;
  className?: string;
}

function openExternal(href: string) {
  void window.studio?.openExternal?.(href);
}

const components: Components = {
  pre({ children }) {
    const codeChild = Array.isArray(children)
      ? children.find((child) => isValidElement(child))
      : children;
    if (isValidElement<{ className?: string; children?: ReactNode }>(codeChild)) {
      const match = /language-([\w+-]+)/.exec(codeChild.props.className ?? '');
      const raw = codeChild.props.children;
      const code = Array.isArray(raw) ? raw.join('') : typeof raw === 'string' ? raw : String(raw ?? '');
      return (
        <CodeBlock
          code={code.replace(/\n$/, '')}
          language={match?.[1]}
          className="my-2"
          bodyClassName="max-h-[320px]"
        />
      );
    }
    return (
      <pre className="my-2 overflow-auto rounded-xl border border-hairline bg-code p-3 font-mono text-[11.5px] leading-[1.65] text-ink/90">
        {children}
      </pre>
    );
  },
  code({ children }) {
    return (
      <code className="rounded-[5px] border border-hairline bg-code px-1 py-px font-mono text-[0.9em] text-accent-ink">
        {children}
      </code>
    );
  },
  a({ href, children }) {
    return (
      <a
        href={href}
        onClick={(event) => {
          event.preventDefault();
          if (href) openExternal(href);
        }}
        className="text-accent-soft underline decoration-accent/40 underline-offset-2 transition-colors hover:decoration-accent"
      >
        {children}
      </a>
    );
  },
  p({ children }) {
    return (
      <p className="my-1.5 whitespace-pre-wrap break-words first:mt-0 last:mb-0 [li_&]:my-0">
        {children}
      </p>
    );
  },
  h1({ children }) {
    return <div className="mb-1.5 mt-3 text-[15px] font-semibold text-ink first:mt-0">{children}</div>;
  },
  h2({ children }) {
    return <div className="mb-1.5 mt-3 text-[15px] font-semibold text-ink first:mt-0">{children}</div>;
  },
  h3({ children }) {
    return <div className="mb-1.5 mt-3 text-[14px] font-semibold text-ink first:mt-0">{children}</div>;
  },
  h4({ children }) {
    return <div className="mb-1.5 mt-3 text-[13px] font-semibold text-ink first:mt-0">{children}</div>;
  },
  strong({ children }) {
    return <strong className="font-semibold text-ink">{children}</strong>;
  },
  em({ children }) {
    return <em className="text-ink-2">{children}</em>;
  },
  ul({ children }) {
    return (
      <ul className="my-1.5 space-y-1 pl-4 [&>li]:relative [&>li]:list-none [&>li]:before:absolute [&>li]:before:-left-3.5 [&>li]:before:top-[0.62em] [&>li]:before:h-1 [&>li]:before:w-1 [&>li]:before:rounded-full [&>li]:before:bg-ink-3">
        {children}
      </ul>
    );
  },
  ol({ children }) {
    return (
      <ol className="my-1.5 list-decimal space-y-1 pl-5 marker:text-[11.5px] marker:text-ink-3">
        {children}
      </ol>
    );
  },
  li({ children }) {
    return <li className="pl-0.5">{children}</li>;
  },
  blockquote({ children }) {
    return (
      <blockquote className="my-2 border-l-2 border-accent/50 pl-3 text-ink-2">{children}</blockquote>
    );
  },
  hr() {
    return <hr className="my-3 border-hairline" />;
  },
  table({ children }) {
    return (
      <div className="my-2 overflow-x-auto rounded-lg border border-hairline">
        <table className="w-full border-collapse text-left text-[12px]">{children}</table>
      </div>
    );
  },
  thead({ children }) {
    return <thead className="bg-card-2/60 text-ink-2">{children}</thead>;
  },
  tr({ children }) {
    return <tr className="last:[&>td]:border-b-0">{children}</tr>;
  },
  th({ children }) {
    return <th className="border-b border-hairline px-2.5 py-1.5 font-medium">{children}</th>;
  },
  td({ children }) {
    return <td className="border-b border-hairline px-2.5 py-1.5 align-top text-ink-2">{children}</td>;
  },
};

export function Markdown({ text, className }: MarkdownProps) {
  return (
    <div className={className}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
