import { useEffect, useMemo, useRef, useState } from 'react';
import * as CollapsiblePrimitive from '@radix-ui/react-collapsible';
import {
  BookOpen,
  Check,
  ChevronDown,
  FileCode2,
  FileText,
  Image as ImageIcon,
  ListChecks,
  MonitorCheck,
  PackagePlus,
  Search,
  Shapes,
  Wrench,
  X,
  type LucideIcon,
} from 'lucide-react';
import type { UiToolStep } from '../../types';
import {
  extractScreenshotFromToolData,
  formatDuration,
  stringifyPretty,
  toolHint,
} from '../../lib/format';
import { cn, truncate } from '../../lib/utils';
import {
  ChainOfThought,
  ChainOfThoughtContent,
  ChainOfThoughtItem,
  ChainOfThoughtStep,
  ChainOfThoughtTrigger,
} from '../prompt-kit/chain-of-thought';
import { Tool, type ToolPart } from '../prompt-kit/tool';
import { TextShimmer } from '../prompt-kit/text-shimmer';
import { DotsLoader, PulseDotLoader } from '../prompt-kit/loader';

interface ToolTraceGroupProps {
  steps: UiToolStep[];
  defaultOpen?: boolean;
  onPreviewImage?: (src: string, title: string) => void;
}

function iconForStep(step: UiToolStep): LucideIcon {
  const text = `${step.name} ${step.label}`.toLowerCase();
  if (/meshy|3d 生成|生成 3d|generate_3d|generate_model|hunyuan|tripo/.test(text)) return Shapes;
  if (/构建|自检|build|godot|verify|qa/.test(text)) return MonitorCheck;
  if (/方案|计划|plan/.test(text)) return ListChecks;
  if (/技能|skill/.test(text)) return BookOpen;
  if (/检索|搜索|search|asset/.test(text)) return Search;
  if (/导入|import|model/.test(text)) return PackagePlus;
  if (/编辑|写入|write|edit|patch/.test(text)) return FileCode2;
  if (/读取|read|file/.test(text)) return FileText;
  return Wrench;
}

function statusTone(status: UiToolStep['status']): string {
  if (status === 'running') return 'border-accent/35 bg-accent/12 text-accent-soft';
  if (status === 'error') return 'border-danger/30 bg-danger/10 text-danger';
  return 'border-hairline bg-card-2 text-ink-3';
}

function toToolPart(step: UiToolStep): ToolPart {
  const state = step.status === 'running' ? 'running' : step.status === 'error' ? 'error' : 'done';
  return {
    type: step.name || step.label,
    state,
    input: step.args,
    output: step.data,
    toolCallId: step.id,
    errorText: step.status === 'error' ? step.summary?.trim() || '工具执行失败' : undefined,
  };
}

interface StepRowProps {
  step: UiToolStep;
  isLast: boolean;
  onPreviewImage?: (src: string, title: string) => void;
}

function ToolStep({ step, isLast, onPreviewImage }: StepRowProps) {
  const [open, setOpen] = useState(false);
  const Icon = iconForStep(step);
  const hint = toolHint(step.args);
  const screenshot = extractScreenshotFromToolData(step.data);
  const argsText = step.args === undefined || step.args === null ? '' : stringifyPretty(step.args);
  const dataText = step.data === undefined || step.data === null ? '' : stringifyPretty(step.data);
  const summary = step.summary?.trim() ?? '';
  const expandable = Boolean(argsText || dataText || screenshot || summary.length > 56);
  const duration = formatDuration(step.durationMs);
  const running = step.status === 'running';

  return (
    <ChainOfThoughtStep isLast={isLast} open={open} onOpenChange={setOpen}>
      <ChainOfThoughtTrigger
        leftIcon={
          <span
            className={cn(
              'flex h-5 w-5 items-center justify-center rounded-md border transition-colors',
              statusTone(step.status),
            )}
          >
            <Icon size={11.5} strokeWidth={1.9} />
          </span>
        }
        hideChevron={!expandable}
        swapIconOnHover={expandable}
        disabled={!expandable}
        className={cn('py-1', !expandable && 'hover:bg-transparent')}
      >
        <span className="flex min-w-0 items-center gap-2">
          <span className="min-w-0 flex-1">
            <span className="flex min-w-0 items-center gap-1.5">
              {running ? (
                <TextShimmer className="truncate text-[12px]" duration={2.2} spread={18}>
                  {step.label}
                </TextShimmer>
              ) : (
                <span
                  className={cn(
                    'truncate text-[12px] font-medium',
                    step.status === 'error' ? 'text-danger' : 'text-ink',
                  )}
                >
                  {step.label}
                </span>
              )}
              {hint ? <span className="min-w-0 truncate font-mono text-[10.5px] text-ink-3">{hint}</span> : null}
            </span>
            {!open && summary ? (
              <span className="mt-0.5 block truncate text-[11px] leading-relaxed text-ink-3">
                {truncate(summary, 96)}
              </span>
            ) : null}
          </span>

          <span className="flex shrink-0 items-center gap-1.5">
            {duration ? (
              <span className="font-mono text-[10.5px] tabular-nums text-ink-3">{duration}</span>
            ) : null}
            {running ? (
              <DotsLoader size="sm" className="text-accent-soft" />
            ) : step.status === 'error' ? (
              <X size={12} className="text-danger" />
            ) : (
              <Check size={12} className="text-ok" />
            )}
          </span>
        </span>
      </ChainOfThoughtTrigger>

      {expandable ? (
        <ChainOfThoughtContent>
          <ChainOfThoughtItem>
            <Tool toolPart={toToolPart(step)} embedded className="bg-card/55">
              {summary ? (
                <div>
                  <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-ink-3">结果</div>
                  <div className="whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-ink-2">
                    {summary}
                  </div>
                </div>
              ) : null}
              {screenshot ? (
                <div>
                  <div className="mb-1.5 flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">
                    <ImageIcon size={11} />
                    视觉自检截图
                  </div>
                  <button
                    type="button"
                    onClick={() => onPreviewImage?.(screenshot, '视觉自检截图')}
                    className="group block w-full overflow-hidden rounded-lg border border-hairline bg-black/40 transition-colors hover:border-hairline-strong"
                  >
                    <img
                      src={screenshot}
                      alt="视觉自检截图"
                      className="max-h-56 w-full object-cover object-top transition-opacity group-hover:opacity-90"
                    />
                  </button>
                </div>
              ) : null}
            </Tool>
          </ChainOfThoughtItem>
        </ChainOfThoughtContent>
      ) : null}
    </ChainOfThoughtStep>
  );
}

export function ToolTraceGroup({ steps, defaultOpen, onPreviewImage }: ToolTraceGroupProps) {
  const meta = useMemo(() => {
    const running = steps.some((step) => step.status === 'running');
    const failed = steps.filter((step) => step.status === 'error').length;
    const totalMs = steps.reduce((sum, step) => sum + (step.durationMs ?? 0), 0);
    return { running, failed, totalMs };
  }, [steps]);

  const [open, setOpen] = useState<boolean>(() => defaultOpen ?? meta.running);
  const userToggledRef = useRef(false);
  const prevRunningRef = useRef(meta.running);

  useEffect(() => {
    const wasRunning = prevRunningRef.current;
    prevRunningRef.current = meta.running;
    if (userToggledRef.current) return;
    if (!wasRunning && meta.running) {
      setOpen(true);
    } else if (wasRunning && !meta.running) {
      setOpen(false);
    }
  }, [meta.running]);

  const handleOpenChange = (next: boolean) => {
    userToggledRef.current = true;
    setOpen(next);
  };

  if (steps.length === 0) return null;

  return (
    <CollapsiblePrimitive.Root
      open={open}
      onOpenChange={handleOpenChange}
      className="rounded-xl border border-hairline bg-card/55"
    >
      <CollapsiblePrimitive.Trigger
        data-trace-group-trigger="true"
        className="group flex w-full cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-left transition-colors hover:bg-hover"
      >
        <span className="relative flex h-4 w-4 shrink-0 items-center justify-center">
          {meta.running ? (
            <PulseDotLoader size="sm" className="text-accent-soft" />
          ) : meta.failed > 0 ? (
            <span className="h-1.5 w-1.5 rounded-full bg-danger" />
          ) : (
            <span className="h-1.5 w-1.5 rounded-full bg-ok/80" />
          )}
        </span>
        <span className="text-[12px] font-medium text-ink-2">执行轨迹</span>
        <span className="text-[11px] text-ink-3">
          {steps.length} 步
          {meta.running ? ' · 执行中' : meta.failed > 0 ? ` · ${meta.failed} 步失败` : ''}
        </span>
        {meta.totalMs > 0 ? (
          <span className="font-mono text-[10.5px] tabular-nums text-ink-3">{formatDuration(meta.totalMs)}</span>
        ) : null}
        {meta.running ? (
          <TextShimmer className="ml-auto truncate text-[11px]" duration={2.4} spread={16}>
            运行中
          </TextShimmer>
        ) : null}
        <ChevronDown
          size={13}
          className={cn(
            'shrink-0 text-ink-3 transition-transform duration-150 group-data-[state=open]:rotate-180',
            !meta.running && 'ml-auto',
          )}
        />
      </CollapsiblePrimitive.Trigger>

      <CollapsiblePrimitive.Content className="overflow-hidden data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down">
        <div className="px-2 pb-2 pt-0.5">
          <ChainOfThought>
            {steps.map((step, index) => (
              <ToolStep
                key={step.id}
                step={step}
                isLast={index === steps.length - 1}
                onPreviewImage={onPreviewImage}
              />
            ))}
          </ChainOfThought>
        </div>
      </CollapsiblePrimitive.Content>
    </CollapsiblePrimitive.Root>
  );
}
