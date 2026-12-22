import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  CircleDashed,
  Copy,
  Hammer,
  Image as ImageIcon,
  Loader2,
  MonitorPlay,
  ScrollText,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import type { BuildState, ProjectState } from '../../types';
import { resolveUrl, withCacheBust } from '../../lib/api';
import { cn, copyText } from '../../lib/utils';
import { btnBase, btnSecondary, btnSize } from '../../lib/styles';
import { Tip } from '../ui/Tooltip';

interface BuildLogsProps {
  project: ProjectState | null;
  build: BuildState | null;
  versionLabel: string | null;
  previewNonce: number;
  running: boolean;
  stage: string | null;
  rebuilding: boolean;
  onPreviewImage: (src: string, title: string) => void;
  onGoToStage: () => void;
  onRebuild: () => void;
}

type PillState = 'ok' | 'error' | 'running' | 'pending';

interface CheckPill {
  id: string;
  label: string;
  hint: string;
  state: PillState;
}

const PILL_STYLE: Record<PillState, { box: string; icon: string; text: string }> = {
  ok: { box: 'border-ok/25 bg-ok/8', icon: 'text-ok', text: '通过' },
  error: { box: 'border-danger/25 bg-danger/8', icon: 'text-danger', text: '失败' },
  running: { box: 'border-accent/30 bg-accent/8', icon: 'text-accent-soft', text: '进行中' },
  pending: { box: 'border-hairline bg-card', icon: 'text-ink-3', text: '待构建' },
};

function pillIcon(state: PillState): LucideIcon {
  if (state === 'ok') return CheckCircle2;
  if (state === 'error') return XCircle;
  if (state === 'running') return Loader2;
  return CircleDashed;
}

export function BuildLogs({
  project,
  build,
  versionLabel,
  previewNonce,
  running,
  stage,
  rebuilding,
  onPreviewImage,
  onGoToStage,
  onRebuild,
}: BuildLogsProps) {
  const [copied, setCopied] = useState(false);

  const screenshot = withCacheBust(
    resolveUrl(build?.screenshot_url ?? project?.screenshot_url ?? null),
    previewNonce,
  );

  const pills = useMemo<CheckPill[]>(() => {
    const buildingNow = running || rebuilding || project?.status === 'building';
    if (!build) {
      return [
        { id: 'import', label: 'Import', hint: '资源导入', state: buildingNow ? 'running' : 'pending' },
        { id: 'boot', label: 'Boot', hint: '场景启动', state: 'pending' },
        { id: 'webgl', label: 'WebGL', hint: '网页导出', state: 'pending' },
        { id: 'qa', label: 'QA', hint: '视觉自检', state: 'pending' },
      ];
    }
    const ok = build.ok;
    const webReady = build.web_ready;
    const hasErrors = build.errors.length > 0;
    const importedOk = build.imported ?? (ok || webReady);
    const startedOk = build.started ?? (ok && (webReady || Boolean(build.screenshot_url)));
    const qaOk = ok && (Boolean(build.screenshot_url) || webReady);
    return [
      {
        id: 'import',
        label: 'Import',
        hint: '资源导入',
        state: importedOk ? 'ok' : buildingNow ? 'running' : 'error',
      },
      {
        id: 'boot',
        label: 'Boot',
        hint: '场景启动',
        state: startedOk ? 'ok' : buildingNow ? 'running' : 'error',
      },
      {
        id: 'webgl',
        label: 'WebGL',
        hint: '网页导出',
        state: webReady ? 'ok' : buildingNow ? 'running' : hasErrors || !ok ? 'error' : 'pending',
      },
      {
        id: 'qa',
        label: 'QA',
        hint: '视觉自检',
        state: qaOk ? 'ok' : buildingNow ? 'running' : 'error',
      },
    ];
  }, [build, running, rebuilding, project?.status]);

  const logLines = useMemo(() => {
    const lines: Array<{ tone: 'meta' | 'ok' | 'error' | 'warn' | 'normal' | 'cmd'; text: string }> = [];
    if (!build) {
      if (running || rebuilding) {
        lines.push({ tone: 'cmd', text: '$ godot --headless --import . && godot --headless --export-release "Web" build/index.html' });
        lines.push({ tone: 'meta', text: `[agent] ${stage || '正在准备构建…'}` });
      } else {
        lines.push({ tone: 'meta', text: '// 暂无构建日志' });
        lines.push({ tone: 'meta', text: '// 在左侧对话中发送需求，或点击右上角「重构」触发一次构建。' });
      }
      return lines;
    }
    lines.push({ tone: 'cmd', text: '$ godot --headless --import . && godot --headless --export-release "Web" build/index.html' });
    lines.push({
      tone: build.ok ? 'ok' : 'error',
      text: `[build] ok=${build.ok} web_ready=${build.web_ready}${build.version ? ` version=${build.version}` : ''}`,
    });
    if (build.preview_url) lines.push({ tone: 'normal', text: `[preview] ${build.preview_url}` });
    lines.push({ tone: 'normal', text: `[qa] screenshot=${build.screenshot_url ?? 'none'}` });
    for (const error of build.errors) {
      for (const part of error.split(/\r?\n/)) {
        if (part.trim()) lines.push({ tone: 'error', text: `[error] ${part}` });
      }
    }
    for (const log of build.logs ?? []) {
      for (const part of log.split(/\r?\n/)) {
        if (!part.trim()) continue;
        const tone: 'error' | 'warn' | 'normal' = /\berror\b|ERROR|Failed|failed/i.test(part)
          ? 'error'
          : /\bwarn|WARNING/i.test(part)
            ? 'warn'
            : 'normal';
        lines.push({ tone, text: part });
      }
    }
    return lines;
  }, [build, running, rebuilding, stage]);

  const plainLogs = useMemo(() => logLines.map((line) => line.text).join('\n'), [logLines]);

  if (!project) {
    return (
      <div className="relative flex h-full flex-col items-center justify-center overflow-hidden px-8 text-center">
        <div className="studio-grid pointer-events-none absolute inset-0 opacity-40 mask-fade-edges" />
        <div className="relative flex flex-col items-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-2">
            <ScrollText size={20} />
          </span>
          <div className="mt-4 text-[14px] font-medium text-ink">构建日志</div>
          <p className="mt-1.5 max-w-[300px] text-[12px] leading-relaxed text-ink-3">
            选择或新建项目后，这里会显示 Godot 导入、启动、WebGL 导出与视觉自检的结果和完整日志输出。
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header */}
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-hairline bg-panel/60 px-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <span className="flex items-center gap-1.5 text-[11.5px] font-medium text-ink-2">
            <ScrollText size={13} className="text-ink-3" />
            构建与自检
          </span>
          <span className="rounded-md border border-hairline bg-card px-1.5 py-0.5 font-mono text-[10px] text-ink-3">
            {versionLabel ?? 'v0'}
          </span>
          {build ? (
            <span
              className={cn(
                'truncate text-[11px]',
                build.ok ? 'text-ok' : 'text-danger',
              )}
            >
              {build.ok ? '最近一次构建通过' : '最近一次构建失败'}
            </span>
          ) : (
            <span className="truncate text-[11px] text-ink-3">尚未构建</span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={onGoToStage}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2 text-[11.5px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
          >
            <MonitorPlay size={12.5} />
            舞台
          </button>
          <button
            type="button"
            disabled={rebuilding}
            onClick={onRebuild}
            className={cn(btnBase, btnSecondary, btnSize.xs)}
          >
            {rebuilding ? <Loader2 size={12} className="animate-spin" /> : <Hammer size={12} />}
            重新构建
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        {/* Check pills */}
        <div className="grid grid-cols-4 gap-2">
          {pills.map((pill) => {
            const Icon = pillIcon(pill.state);
            const style = PILL_STYLE[pill.state];
            return (
              <div key={pill.id} className={cn('rounded-xl border p-2.5', style.box)}>
                <div className="flex items-center gap-1.5">
                  <Icon size={13} className={cn(style.icon, pill.state === 'running' && 'animate-spin')} />
                  <span className="text-[12px] font-semibold tracking-tight text-ink">{pill.label}</span>
                </div>
                <div className="mt-1 flex items-center justify-between gap-1 text-[10px]">
                  <span className="truncate text-ink-3">{pill.hint}</span>
                  <span className={cn('shrink-0 font-medium', style.icon)}>{style.text}</span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Errors */}
        {build && build.errors.length > 0 ? (
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-danger">
              <AlertTriangle size={12.5} />
              构建错误
              <span className="rounded-full bg-danger/12 px-1.5 py-px font-mono text-[10px]">
                {build.errors.length}
              </span>
            </div>
            <div className="space-y-1.5">
              {build.errors.map((error, index) => (
                <div
                  key={index}
                  className="whitespace-pre-wrap break-words rounded-lg border border-danger/20 bg-danger/8 px-2.5 py-2 font-mono text-[11px] leading-relaxed text-danger"
                >
                  {error}
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* Visual QA screenshot */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[11px] font-medium text-ink-2">
              <ImageIcon size={12.5} className="text-ink-3" />
              Visual QA 视觉自检
            </span>
            {screenshot ? (
              <button
                type="button"
                onClick={() => onPreviewImage(screenshot, 'Visual QA 视觉自检截图')}
                className="text-[11px] text-accent-soft transition-colors hover:text-accent-ink"
              >
                查看大图
              </button>
            ) : null}
          </div>
          {screenshot ? (
            <button
              type="button"
              onClick={() => onPreviewImage(screenshot, 'Visual QA 视觉自检截图')}
              className="group block w-full overflow-hidden rounded-xl border border-hairline bg-black/40 text-left"
            >
              <img
                src={screenshot}
                alt="Visual QA 视觉自检截图"
                className="max-h-[240px] w-full object-cover object-top transition-opacity group-hover:opacity-92"
              />
              <div className="flex items-center justify-between border-t border-hairline bg-card/80 px-2.5 py-1.5 text-[10.5px] text-ink-3">
                <span>最近一次自检截图</span>
                <span className="font-mono">{versionLabel ?? '—'}</span>
              </div>
            </button>
          ) : (
            <div className="flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-hairline bg-card/40 px-4 py-6 text-center">
              <ImageIcon size={18} className="text-ink-3" />
              <span className="text-[11.5px] text-ink-3">尚未生成视觉自检截图</span>
            </div>
          )}
        </div>

        {/* Log output */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-medium text-ink-2">构建输出</span>
            <Tip label={copied ? '已复制' : '复制日志'} side="left">
              <button
                type="button"
                aria-label="复制日志"
                onClick={() => {
                  void copyText(plainLogs).then((ok) => {
                    if (!ok) return;
                    setCopied(true);
                    window.setTimeout(() => setCopied(false), 1500);
                  });
                }}
                className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
              >
                {copied ? <Check size={12.5} className="text-ok" /> : <Copy size={12.5} />}
              </button>
            </Tip>
          </div>
          <div className="overflow-hidden rounded-xl border border-hairline bg-code">
            <div className="max-h-[300px] overflow-auto p-3 font-mono text-[11px] leading-[1.75]">
              <div className="w-max min-w-full">
                {logLines.map((line, index) => (
                  <div
                    key={index}
                    className={cn(
                      'whitespace-pre',
                      line.tone === 'cmd' && 'text-accent-ink',
                      line.tone === 'meta' && 'text-ink-3',
                      line.tone === 'ok' && 'text-ok',
                      line.tone === 'error' && 'text-danger',
                      line.tone === 'warn' && 'text-warn',
                      line.tone === 'normal' && 'text-ink-2',
                    )}
                  >
                    {line.text}
                  </div>
                ))}
                {running || rebuilding ? (
                  <div className="flex items-center gap-1.5 pt-1 text-accent-soft">
                    <Loader2 size={11} className="animate-spin" />
                    <span>{stage || '正在构建…'}</span>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
