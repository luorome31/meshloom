import { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  BookOpen,
  Check,
  ChevronDown,
  FileCode2,
  FileText,
  Image as ImageIcon,
  ListChecks,
  Loader2,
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

interface ToolTraceGroupProps {
  steps: UiToolStep[];
  defaultOpen?: boolean;
  onPreviewImage?: (src: string, title: string) => void;
}

function iconForStep(step: UiToolStep): LucideIcon {
  const text = `${step.name} ${step.label}`.toLowerCase();
  if (/meshy|3d 生成|generate_3d|generate_model/.test(text)) return Shapes;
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
  if (status === 'running') return 'border-accent/40 bg-accent/10 text-accent-soft';
  if (status === 'error') return 'border-danger/30 bg-danger/10 text-danger';
  return 'border-hairline bg-card-2 text-ink-3';
}

interface StepRowProps {
  step: UiToolStep;
  isLast: boolean;
  onPreviewImage?: (src: string, title: string) => void;
}

function StepRow({ step, isLast, onPreviewImage }: StepRowProps) {
  const [expanded, setExpanded] = useState(false);
  const Icon = iconForStep(step);
  const hint = toolHint(step.args);
  const screenshot = extractScreenshotFromToolData(step.data);
  const argsText = step.args === undefined || step.args === null ? '' : stringifyPretty(step.args);
  const dataText = step.data === undefined || step.data === null ? '' : stringifyPretty(step.data);
  const summary = step.summary?.trim() ?? '';
  const expandable = Boolean(argsText || dataText || screenshot || summary.length > 56);
  const duration = formatDuration(step.durationMs);

  const rowContent = (
    <>
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-center gap-1.5">
          <span
            className={cn(
              'shrink-0 text-[12px] font-medium',
              step.status === 'running' ? 'text-ink' : step.status === 'error' ? 'text-danger' : 'text-ink-2',
            )}
          >
            {step.label}
          </span>
          {hint ? <span className="min-w-0 truncate font-mono text-[10.5px] text-ink-3">{hint}</span> : null}
        </span>
        {!expanded && summary ? (
          <span className="mt-0.5 block truncate text-[11px] leading-relaxed text-ink-3">
            {truncate(summary, 96)}
          </span>
        ) : null}
      </span>

      <span className="flex shrink-0 items-center gap-1.5 pt-px">
        {duration ? <span className="font-mono text-[10.5px] tabular-nums text-ink-3">{duration}</span> : null}
        {step.status === 'running' ? (
          <Loader2 size={12} className="animate-spin text-accent-soft" />
        ) : step.status === 'error' ? (
          <X size={12} className="text-danger" />
        ) : (
          <Check size={12} className="text-ok" />
        )}
        {expandable ? (
          <ChevronDown
            size={12}
            className={cn('text-ink-3 transition-transform duration-150', expanded && 'rotate-180')}
          />
        ) : null}
      </span>
    </>
  );

  return (
    <div className="flex gap-2.5">
      <div className="relative flex w-[22px] shrink-0 justify-center">
        {!isLast ? (
          <span className="absolute left-1/2 top-[24px] h-[calc(100%-14px)] w-px -translate-x-1/2 bg-hairline" />
        ) : null}
        <span
          className={cn(
            'relative z-10 mt-0.5 flex h-[22px] w-[22px] items-center justify-center rounded-md border',
            statusTone(step.status),
          )}
        >
          <Icon size={12} strokeWidth={1.9} />
        </span>
      </div>

      <div className="min-w-0 flex-1 pb-0.5">
        {expandable ? (
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
            className="-mx-1.5 flex w-[calc(100%+12px)] items-start gap-2 rounded-lg px-1.5 py-1 text-left transition-colors hover:bg-hover"
          >
            {rowContent}
          </button>
        ) : (
          <div className="flex items-start gap-2 px-0 py-1">{rowContent}</div>
        )}

        <AnimatePresence initial={false}>
          {expanded ? (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
              className="overflow-hidden"
            >
              <div className="mb-2 ml-0.5 mt-1 space-y-2.5 rounded-lg border border-hairline bg-code/80 p-2.5">
                {argsText ? (
                  <div>
                    <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">参数</div>
                    <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] leading-relaxed text-ink-2">
                      {argsText}
                    </pre>
                  </div>
                ) : null}
                {summary ? (
                  <div>
                    <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">结果</div>
                    <div className="whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-ink-2">
                      {summary}
                    </div>
                  </div>
                ) : null}
                {screenshot ? (
                  <div>
                    <div className="mb-1 flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">
                      <ImageIcon size={11} />
                      视觉自检截图
                    </div>
                    <button
                      type="button"
                      onClick={() => onPreviewImage?.(screenshot, '视觉自检截图')}
                      className="group block w-full overflow-hidden rounded-lg border border-hairline bg-black/40"
                    >
                      <img
                        src={screenshot}
                        alt="视觉自检截图"
                        className="max-h-56 w-full object-cover object-top transition-opacity group-hover:opacity-90"
                      />
                    </button>
                  </div>
                ) : null}
                {dataText && dataText !== summary ? (
                  <div>
                    <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">返回数据</div>
                    <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] leading-relaxed text-ink-2">
                      {dataText}
                    </pre>
                  </div>
                ) : null}
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>
      </div>
    </div>
  );
}

export function ToolTraceGroup({ steps, defaultOpen = true, onPreviewImage }: ToolTraceGroupProps) {
  const [open, setOpen] = useState(defaultOpen);

  const meta = useMemo(() => {
    const running = steps.some((step) => step.status === 'running');
    const failed = steps.filter((step) => step.status === 'error').length;
    const totalMs = steps.reduce((sum, step) => sum + (step.durationMs ?? 0), 0);
    return { running, failed, totalMs };
  }, [steps]);

  if (steps.length === 0) return null;

  return (
    <div className="rounded-xl border border-hairline bg-card/55 px-2 py-1.5">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="-mx-0.5 flex w-[calc(100%+4px)] items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-hover"
      >
        <span className="relative flex h-4 w-4 shrink-0 items-center justify-center">
          {meta.running ? (
            <>
              <span className="absolute h-2 w-2 rounded-full bg-accent-soft" />
              <span className="absolute h-2 w-2 animate-ping rounded-full bg-accent-soft/60" />
            </>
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
        <ChevronDown
          size={13}
          className={cn('ml-auto shrink-0 text-ink-3 transition-transform duration-150', open && 'rotate-180')}
        />
      </button>

      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className="overflow-hidden"
          >
            <div className="px-1 pb-1 pt-1.5">
              {steps.map((step, index) => (
                <StepRow
                  key={step.id}
                  step={step}
                  isLast={index === steps.length - 1}
                  onPreviewImage={onPreviewImage}
                />
              ))}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
