import { useEffect, useMemo, useState } from 'react';
import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import {
  AlertTriangle,
  Check,
  ChevronDown,
  GitBranch,
  History,
  Image as ImageIcon,
  Loader2,
  MonitorPlay,
  Play,
  RotateCcw,
  ScrollText,
} from 'lucide-react';
import type { BuildState, ProjectState, VersionEntry } from '../../types';
import {
  resolvePreviewUrl,
  resolveUrl,
  withCacheBust,
} from '../../lib/api';
import { formatRelativeTime } from '../../lib/format';
import { cn } from '../../lib/utils';
import { menuContent, menuItem } from '../../lib/styles';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Tip } from '../ui/Tooltip';

interface StagePaneProps {
  project: ProjectState | null;
  versions: VersionEntry[];
  build: BuildState | null;
  previewBase: string;
  previewNonce: number;
  stage: string | null;
  running: boolean;
  nativePlaying: boolean;
  onReloadPreview: () => void;
  onNativePlay: () => void;
  onRollback: (commit: string) => Promise<void>;
  onOpenGodot: () => void;
  onGoToLogs: () => void;
  onPreviewImage: (src: string, title: string) => void;
}

export function StagePane({
  project,
  versions,
  build,
  previewBase,
  previewNonce,
  stage,
  running,
  nativePlaying,
  onReloadPreview,
  onNativePlay,
  onRollback,
  onOpenGodot,
  onGoToLogs,
  onPreviewImage,
}: StagePaneProps) {
  const [selectedCommit, setSelectedCommit] = useState<string | null>(null);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [iframeLoading, setIframeLoading] = useState(false);

  const currentEntry = useMemo(
    () => versions.find((entry) => entry.isCurrent) ?? versions[versions.length - 1] ?? null,
    [versions],
  );

  const selectedEntry = useMemo(() => {
    if (!selectedCommit) return currentEntry;
    return versions.find((entry) => entry.commit === selectedCommit) ?? currentEntry;
  }, [versions, selectedCommit, currentEntry]);

  useEffect(() => {
    setSelectedCommit(null);
  }, [project?.id]);

  const previewUrl = resolvePreviewUrl(build?.preview_url ?? project?.preview_url ?? null, previewBase, previewNonce);
  const screenshot = withCacheBust(
    resolveUrl(build?.screenshot_url ?? project?.screenshot_url ?? null),
    previewNonce,
  );

  useEffect(() => {
    if (!previewUrl) {
      setIframeLoading(false);
      return;
    }
    setIframeLoading(true);
  }, [previewUrl]);

  const isHistoricalSelection = Boolean(
    selectedEntry && currentEntry && selectedEntry.commit !== currentEntry.commit,
  );
  const canRollback = Boolean(project && isHistoricalSelection && selectedEntry?.commit);

  const hasBuildFailure = Boolean(build && (!build.ok || build.errors.length > 0) && !build.web_ready);
  const buildingNow = running && !previewUrl;

  const orderedVersions = useMemo(() => [...versions].reverse(), [versions]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Compact top bar */}
      <div className="no-scrollbar flex h-10 shrink-0 items-center gap-1.5 overflow-x-auto border-b border-hairline bg-panel/60 px-2.5">
        <DropdownMenu.Root>
          <DropdownMenu.Trigger asChild>
            <button
              type="button"
              disabled={!project || versions.length === 0}
              className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-lg border border-hairline bg-card px-2 text-[11.5px] text-ink-2 transition-colors hover:border-hairline-strong hover:text-ink disabled:opacity-40"
            >
              <GitBranch size={12} className="text-ink-3" />
              <span className="font-mono font-medium text-ink">{selectedEntry?.label ?? 'v0'}</span>
              {selectedEntry?.short ? (
                <span className="font-mono text-[10.5px] text-ink-3">{selectedEntry.short}</span>
              ) : null}
              <ChevronDown size={11} className="text-ink-3" />
            </button>
          </DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content
              align="start"
              sideOffset={6}
              collisionPadding={8}
              className={cn(menuContent, 'max-h-[320px] w-[290px] overflow-y-auto')}
            >
              <div className="px-2.5 pb-1 pt-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-ink-3">
                Git 版本历史
              </div>
              {orderedVersions.length === 0 ? (
                <div className="px-2.5 py-3 text-[11.5px] text-ink-3">暂无版本记录</div>
              ) : (
                orderedVersions.map((entry) => {
                  const active = selectedEntry?.commit === entry.commit;
                  return (
                    <DropdownMenu.Item
                      key={entry.commit || entry.label}
                      className={cn(menuItem, 'items-start gap-2 py-1.5')}
                      onSelect={() => setSelectedCommit(entry.commit)}
                    >
                      <span
                        className={cn(
                          'mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border',
                          active ? 'border-accent bg-accent text-white' : 'border-hairline-strong text-transparent',
                        )}
                      >
                        <Check size={10} strokeWidth={3} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1.5">
                          <span className="font-mono text-[11.5px] font-medium text-ink">{entry.label}</span>
                          <span className="font-mono text-[10px] text-ink-3">{entry.short}</span>
                          {entry.isCurrent ? (
                            <span className="ml-auto rounded-full border border-ok/25 bg-ok/10 px-1.5 py-px text-[9.5px] font-medium text-ok">
                              当前
                            </span>
                          ) : (
                            <span className="ml-auto text-[10px] text-ink-3">
                              {formatRelativeTime(entry.timestamp)}
                            </span>
                          )}
                        </span>
                        {entry.message ? (
                          <span className="mt-0.5 block truncate text-[11px] font-normal text-ink-3">
                            {entry.message}
                          </span>
                        ) : null}
                      </span>
                    </DropdownMenu.Item>
                  );
                })
              )}
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>

        <Tip label={canRollback ? `回退到 ${selectedEntry?.label}` : '在版本下拉中选择一个历史版本后可回退'} side="bottom">
          <button
            type="button"
            disabled={!canRollback}
            onClick={() => setRollbackOpen(true)}
            className={cn(
              'inline-flex h-7 shrink-0 items-center gap-1.5 rounded-lg border px-2 text-[11.5px] font-medium transition-colors disabled:pointer-events-none disabled:opacity-35',
              canRollback
                ? 'border-warn/30 bg-warn/10 text-warn hover:bg-warn/16'
                : 'border-hairline bg-card text-ink-3',
            )}
          >
            <History size={12} />
            回退
          </button>
        </Tip>

        <div className="ml-auto flex shrink-0 items-center gap-1.5 pl-1">
          <Tip label="重载 WebGL 预览" side="bottom">
            <button
              type="button"
              disabled={!project}
              onClick={onReloadPreview}
              className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2 text-[11.5px] text-ink-2 transition-colors hover:bg-hover hover:text-ink disabled:opacity-35"
            >
              <RotateCcw size={12.5} />
              重载预览
            </button>
          </Tip>
          <button
            type="button"
            disabled={!project || nativePlaying}
            onClick={onNativePlay}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-accent/30 bg-accent/15 px-2.5 text-[11.5px] font-medium text-accent-ink transition-colors hover:bg-accent/25 disabled:opacity-40"
          >
            {nativePlaying ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
            原生 Godot 极速试玩
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="relative min-h-0 flex-1 bg-[#06070a]">
        {!project ? (
          <div className="relative flex h-full flex-col items-center justify-center overflow-hidden px-8 text-center">
            <div className="studio-grid pointer-events-none absolute inset-0 opacity-40 mask-fade-edges" />
            <div className="relative flex flex-col items-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-2 shadow-[0_18px_40px_-24px_rgba(0,0,0,0.8)]">
                <MonitorPlay size={20} />
              </span>
              <div className="mt-4 text-[14px] font-medium text-ink">3D 舞台</div>
              <p className="mt-1.5 max-w-[300px] text-[12px] leading-relaxed text-ink-3">
                选择或新建一个项目后，这里会实时呈现可玩的 Godot WebGL 舞台，并在每次构建后自动刷新。
              </p>
            </div>
          </div>
        ) : previewUrl ? (
          <>
            {iframeLoading ? (
              <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-2.5 bg-[#08090c]">
                <Loader2 size={20} className="animate-spin text-accent-soft" />
                <span className="text-[12px] text-ink-2">正在加载 WebGL 预览…</span>
              </div>
            ) : null}
            <iframe
              key={previewUrl}
              src={previewUrl}
              title="Godot WebGL 3D 舞台"
              className="h-full w-full border-0 bg-black"
              allow="fullscreen; autoplay; gamepad; clipboard-write"
              allowFullScreen
              onLoad={() => setIframeLoading(false)}
            />

            {/* Floating status chips */}
            <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 bg-gradient-to-t from-black/55 to-transparent p-3">
              <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-black/55 px-2.5 py-1 text-[10.5px] text-white/85 backdrop-blur-md">
                <span
                  className={cn(
                    'h-1.5 w-1.5 rounded-full',
                    build?.ok === false ? 'bg-danger' : 'bg-ok',
                  )}
                />
                <span className="font-mono">{currentEntry?.label ?? 'v0'}</span>
                <span className="text-white/55">
                  {build?.ok === false ? '构建存在问题' : 'WebGL 预览运行中'}
                </span>
              </div>
              {screenshot ? (
                <button
                  type="button"
                  onClick={() => onPreviewImage(screenshot, 'Visual QA 视觉自检截图')}
                  className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-black/55 px-2.5 py-1 text-[10.5px] text-white/85 backdrop-blur-md transition-colors hover:bg-black/70 hover:text-white"
                >
                  <ImageIcon size={11.5} />
                  视觉快照
                </button>
              ) : null}
            </div>
          </>
        ) : (
          <div className="relative flex h-full items-center justify-center overflow-y-auto px-6 py-8">
            <div className="studio-grid pointer-events-none absolute inset-0 opacity-35 mask-fade-edges" />
            <div className="relative flex w-full max-w-[420px] flex-col items-center text-center">
              {buildingNow ? (
                <>
                  <div className="relative flex h-14 w-14 items-center justify-center">
                    <span className="absolute inset-0 rounded-full border border-accent/20" />
                    <span className="absolute inset-0 animate-spin rounded-full border border-transparent border-t-accent-soft" />
                    <MonitorPlay size={20} className="text-accent-soft" />
                  </div>
                  <div className="mt-4 text-[14px] font-medium text-ink">正在构建 WebGL 预览…</div>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-ink-3">
                    {stage || 'Godot 正在导入资源、导出并执行视觉自检，完成后舞台会自动刷新。'}
                  </p>
                </>
              ) : hasBuildFailure && build ? (
                <>
                  <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-danger/25 bg-danger/10 text-danger">
                    <AlertTriangle size={20} />
                  </span>
                  <div className="mt-4 text-[14px] font-medium text-ink">最近一次构建未通过</div>
                  <p className="mt-1.5 line-clamp-3 max-w-[360px] break-words text-[12px] leading-relaxed text-ink-3">
                    {build.errors[0] || 'Godot 导出或视觉自检出现错误，请查看构建日志了解详情。'}
                  </p>
                  <div className="mt-4 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={onGoToLogs}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12px] font-medium text-ink transition-colors hover:bg-card-2"
                    >
                      <ScrollText size={13} />
                      查看构建日志
                    </button>
                    <button
                      type="button"
                      onClick={onOpenGodot}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[12px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
                    >
                      在 Godot 中检查
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-2 shadow-[0_18px_40px_-24px_rgba(0,0,0,0.8)]">
                    <MonitorPlay size={20} />
                  </span>
                  <div className="mt-4 text-[14px] font-medium text-ink">等待首次构建</div>
                  <p className="mt-1.5 max-w-[330px] text-[12px] leading-relaxed text-ink-3">
                    在左侧对话中描述你的想法，Agent 完成搭建与 Godot 构建后，可玩的 3D 舞台会自动出现在这里。
                  </p>
                </>
              )}

              {screenshot ? (
                <div className="mt-6 w-full overflow-hidden rounded-xl border border-hairline bg-card text-left shadow-[0_18px_44px_-26px_rgba(0,0,0,0.9)]">
                  <button
                    type="button"
                    onClick={() => onPreviewImage(screenshot, 'Visual QA 视觉自检截图')}
                    className="block w-full overflow-hidden bg-black/40"
                  >
                    <img
                      src={screenshot}
                      alt="Visual QA 视觉自检截图"
                      className="max-h-[220px] w-full object-cover object-top transition-opacity hover:opacity-92"
                    />
                  </button>
                  <div className="flex items-center justify-between gap-2 border-t border-hairline px-3 py-2">
                    <span className="flex items-center gap-1.5 text-[11px] text-ink-2">
                      <ImageIcon size={12} className="text-ink-3" />
                      最近一次视觉自检快照
                    </span>
                    <button
                      type="button"
                      onClick={() => onPreviewImage(screenshot, 'Visual QA 视觉自检截图')}
                      className="text-[11px] text-accent-soft transition-colors hover:text-accent-ink"
                    >
                      查看大图
                    </button>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={rollbackOpen}
        onOpenChange={setRollbackOpen}
        title={`回退到 ${selectedEntry?.label ?? ''}`}
        description={
          <>
            将把 <code className="rounded bg-code px-1 py-px font-mono text-[11px] text-ink-2">work/</code>{' '}
            恢复到版本 <span className="font-mono text-ink">{selectedEntry?.short}</span>{' '}
            的状态，并创建一个新的回退提交、重新构建 WebGL 预览。当前较新的文件改动会被覆盖。
          </>
        }
        confirmLabel="确认回退"
        danger
        onConfirm={async () => {
          if (!selectedEntry?.commit) return;
          await onRollback(selectedEntry.commit);
          setSelectedCommit(null);
        }}
      />
    </div>
  );
}
