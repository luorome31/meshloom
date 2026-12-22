/**
 * Prompt Kit — Tool
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: Studio tokens, Agent state aliases (running / done / error alongside the
 * AI SDK states), an embedded mode for composing inside ChainOfThought steps, extra inspector
 * children (e.g. Visual QA screenshot), and no Next.js directives.
 */
import * as CollapsiblePrimitive from '@radix-ui/react-collapsible';
import { CheckCircle2, ChevronDown, Loader2, Settings2, XCircle } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { cn } from '../../lib/utils';

export type ToolState =
  | 'input-streaming'
  | 'input-available'
  | 'output-available'
  | 'output-error'
  | 'running'
  | 'done'
  | 'error';

export type ToolPart = {
  type: string;
  state: ToolState;
  input?: unknown;
  output?: unknown;
  toolCallId?: string;
  errorText?: string;
};

type NormalizedToolState = 'running' | 'pending' | 'done' | 'error';

function normalizeState(state: ToolState): NormalizedToolState {
  switch (state) {
    case 'input-streaming':
    case 'running':
      return 'running';
    case 'input-available':
      return 'pending';
    case 'output-error':
    case 'error':
      return 'error';
    case 'output-available':
    case 'done':
    default:
      return 'done';
  }
}

const STATE_META: Record<
  NormalizedToolState,
  { label: string; badge: string; icon: ReactNode }
> = {
  running: {
    label: '执行中',
    badge: 'border-accent/35 bg-accent/12 text-accent-soft',
    icon: <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-soft" />,
  },
  pending: {
    label: '准备中',
    badge: 'border-hairline bg-card-2 text-ink-3',
    icon: <Settings2 className="h-3.5 w-3.5 text-ink-3" />,
  },
  done: {
    label: '已完成',
    badge: 'border-ok/25 bg-ok/10 text-ok',
    icon: <CheckCircle2 className="h-3.5 w-3.5 text-ok" />,
  },
  error: {
    label: '出错',
    badge: 'border-danger/30 bg-danger/10 text-danger',
    icon: <XCircle className="h-3.5 w-3.5 text-danger" />,
  },
};

function formatValue(value: unknown): string {
  if (value === null) return 'null';
  if (value === undefined) return 'undefined';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function StateBadge({ state }: { state: NormalizedToolState }) {
  const meta = STATE_META[state];
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center rounded-full border px-1.5 py-px text-[10px] font-medium leading-4',
        meta.badge,
      )}
    >
      {meta.label}
    </span>
  );
}

function ToolDetails({ toolPart, children }: { toolPart: ToolPart; children?: ReactNode }) {
  const state = normalizeState(toolPart.state);
  const { input, output, errorText, toolCallId } = toolPart;
  const inputRecord =
    input && typeof input === 'object' && !Array.isArray(input)
      ? (input as Record<string, unknown>)
      : null;
  const hasInput = inputRecord
    ? Object.keys(inputRecord).length > 0
    : input !== undefined && input !== null && input !== '';
  const hasOutput = output !== undefined && output !== null && output !== '';

  return (
    <div className="space-y-3 p-3">
      {hasInput ? (
        <div>
          <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-ink-3">参数</div>
          <div className="max-h-56 overflow-auto rounded-lg border border-hairline bg-code/80 p-2.5 font-mono text-[11px] leading-relaxed text-ink-2">
            {inputRecord ? (
              Object.entries(inputRecord).map(([key, value]) => (
                <div key={key} className="flex gap-1.5 break-all">
                  <span className="shrink-0 text-ink-3">{key}:</span>
                  <span className="min-w-0 whitespace-pre-wrap">{formatValue(value)}</span>
                </div>
              ))
            ) : (
              <pre className="whitespace-pre-wrap break-all">{formatValue(input)}</pre>
            )}
          </div>
        </div>
      ) : null}

      {state === 'error' && errorText ? (
        <div>
          <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-danger/85">错误</div>
          <div className="rounded-lg border border-danger/25 bg-danger/8 p-2.5 text-[11.5px] leading-relaxed text-danger">
            {errorText}
          </div>
        </div>
      ) : null}

      {hasOutput ? (
        <div>
          <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-ink-3">输出</div>
          <div className="max-h-56 overflow-auto rounded-lg border border-hairline bg-code/80 p-2.5 font-mono text-[11px] leading-relaxed text-ink-2">
            <pre className="whitespace-pre-wrap break-all">{formatValue(output)}</pre>
          </div>
        </div>
      ) : null}

      {state === 'running' && !hasOutput ? (
        <div className="text-[11.5px] text-ink-3">正在等待工具返回结果…</div>
      ) : null}

      {children}

      {toolCallId ? (
        <div className="border-t border-hairline pt-2 font-mono text-[10px] text-ink-3">Call ID · {toolCallId}</div>
      ) : null}
    </div>
  );
}

export type ToolProps = {
  toolPart: ToolPart;
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Render the card body without its own collapsible header (parent owns disclosure). */
  embedded?: boolean;
  className?: string;
  children?: ReactNode;
};

export function Tool({
  toolPart,
  defaultOpen = false,
  open,
  onOpenChange,
  embedded = false,
  className,
  children,
}: ToolProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(defaultOpen);
  const isControlled = open !== undefined;
  const isOpen = isControlled ? open : uncontrolledOpen;
  const handleOpenChange = (next: boolean) => {
    if (!isControlled) setUncontrolledOpen(next);
    onOpenChange?.(next);
  };

  const state = normalizeState(toolPart.state);
  const meta = STATE_META[state];

  if (embedded) {
    return (
      <div className={cn('overflow-hidden rounded-xl border border-hairline bg-card/70', className)}>
        <div className="flex items-center justify-between gap-2 border-b border-hairline bg-card/60 px-3 py-2">
          <span className="flex min-w-0 items-center gap-2">
            {meta.icon}
            <span className="truncate font-mono text-[11px] font-medium text-ink-2">{toolPart.type}</span>
          </span>
          <StateBadge state={state} />
        </div>
        <ToolDetails toolPart={toolPart}>{children}</ToolDetails>
      </div>
    );
  }

  return (
    <CollapsiblePrimitive.Root
      open={isOpen}
      onOpenChange={handleOpenChange}
      className={cn('overflow-hidden rounded-xl border border-hairline bg-card/70', className)}
    >
      <CollapsiblePrimitive.Trigger className="group flex w-full cursor-pointer items-center justify-between gap-2 px-3 py-2 text-left transition-colors hover:bg-hover data-[state=open]:bg-card-2/60">
        <span className="flex min-w-0 items-center gap-2">
          {meta.icon}
          <span className="truncate font-mono text-[11.5px] font-medium text-ink">{toolPart.type}</span>
          <StateBadge state={state} />
        </span>
        <ChevronDown
          className={cn(
            'h-3.5 w-3.5 shrink-0 text-ink-3 transition-transform duration-150',
            isOpen && 'rotate-180',
          )}
        />
      </CollapsiblePrimitive.Trigger>
      <CollapsiblePrimitive.Content
        className={cn(
          'overflow-hidden border-t border-hairline',
          'data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down',
        )}
      >
        <ToolDetails toolPart={toolPart}>{children}</ToolDetails>
      </CollapsiblePrimitive.Content>
    </CollapsiblePrimitive.Root>
  );
}
