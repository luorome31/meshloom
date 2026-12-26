import { useState } from 'react';
import {
  ChevronRight,
  Cpu,
  Library,
  Plus,
  Settings,
  Trash2,
} from 'lucide-react';
import type { CostInfo, ProjectSummary, SettingsResponse } from '../types';
import {
  formatCredits,
  formatModelDisplayName,
  formatRelativeTime,
  formatTokens,
  formatUsd,
  normalizeVersions,
} from '../lib/format';
import { cn } from '../lib/utils';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { Tip } from './ui/Tooltip';

interface SidebarProps {
  open: boolean;
  projects: ProjectSummary[];
  loading: boolean;
  activeId: string | null;
  onSelectProject: (id: string) => void;
  onNewProject: () => void;
  onDeleteProject: (id: string) => Promise<void>;
  onOpenAssets: () => void;
  onOpenSettings: () => void;
  settings: SettingsResponse | null;
  cost: CostInfo | null;
  backendOnline: boolean | null;
}

function summaryStatus(project: ProjectSummary): { color: string; pulse: boolean; label: string } {
  if (project.running) return { color: 'bg-warn', pulse: true, label: 'Agent 执行中' };
  if (project.pending_approval) return { color: 'bg-warn', pulse: false, label: '等待确认' };
  const status = (project.status ?? '').toLowerCase();
  if (status === 'error' || status === 'failed') return { color: 'bg-danger', pulse: false, label: '出错' };
  if (status === 'building') return { color: 'bg-warn', pulse: true, label: '构建中' };
  if (status === 'idle' || status === 'new' || status === '') return { color: 'bg-ink-3', pulse: false, label: '待开始' };
  return { color: 'bg-ok', pulse: false, label: '就绪' };
}

export function Sidebar({
  open,
  projects,
  loading,
  activeId,
  onSelectProject,
  onNewProject,
  onDeleteProject,
  onOpenAssets,
  onOpenSettings,
  settings,
  cost,
  backendOnline,
}: SidebarProps) {
  const [pendingDelete, setPendingDelete] = useState<ProjectSummary | null>(null);

  const llmMode = (
    settings?.llm_mode ||
    (settings?.llm_protocol === 'mock' ? 'mock' : settings?.llm_protocol) ||
    ''
  ).toLowerCase();
  const isMock = llmMode === 'mock';
  const modelName = isMock
    ? '模拟模式 (Mock)'
    : formatModelDisplayName(settings?.llm_model) || '未配置模型';
  const tokens = cost?.llm_tokens ?? 0;
  const usd = cost?.llm_usd_est ?? 0;
  const credits = cost?.meshy_credits ?? 0;

  return (
    <>
      <aside
        className={cn(
          'relative z-20 shrink-0 overflow-hidden border-r bg-sidebar transition-[width,border-color] duration-200 ease-out',
          open ? 'w-60 border-hairline' : 'w-0 border-transparent',
        )}
      >
        <div className="flex h-full w-60 flex-col">
          {/* New project */}
          <div className="p-2.5 pb-1.5">
            <button
              type="button"
              onClick={onNewProject}
              className={cn(
                'group flex h-9 w-full items-center gap-2 rounded-xl border border-dashed px-3 text-[12.5px] font-medium transition-colors',
                activeId === null
                  ? 'border-accent/50 bg-accent/10 text-ink'
                  : 'border-hairline-strong/80 bg-card/40 text-ink-2 hover:border-accent/50 hover:bg-accent/8 hover:text-ink',
              )}
            >
              <span
                className={cn(
                  'flex h-5 w-5 items-center justify-center rounded-md border transition-colors',
                  activeId === null
                    ? 'border-accent/40 bg-accent/20 text-accent-ink'
                    : 'border-hairline bg-card text-ink-3 group-hover:border-accent/40 group-hover:text-accent-soft',
                )}
              >
                <Plus size={12.5} strokeWidth={2.2} />
              </span>
              新建项目
            </button>
          </div>

          {/* Project list */}
          <div className="flex min-h-0 flex-1 flex-col pt-1.5">
            <div className="flex items-center justify-between px-3.5 pb-1.5">
              <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-3">项目</span>
              <span className="font-mono text-[10px] tabular-nums text-ink-3">{projects.length}</span>
            </div>

            <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pb-2">
              {loading && projects.length === 0 ? (
                <div className="space-y-1.5 px-1 pt-1">
                  {[0, 1, 2, 3].map((i) => (
                    <div key={i} className="flex items-center gap-2 px-1 py-1.5">
                      <div className="skeleton h-1.5 w-1.5 rounded-full" />
                      <div className="flex-1 space-y-1.5">
                        <div className="skeleton h-2.5 w-3/4 rounded" />
                        <div className="skeleton h-2 w-1/2 rounded" />
                      </div>
                    </div>
                  ))}
                </div>
              ) : projects.length === 0 ? (
                <div className="px-2 py-4 text-[11.5px] leading-relaxed text-ink-3">
                  还没有项目。
                  <br />
                  点击上方「新建项目」，用一句话开始搭建。
                </div>
              ) : (
                projects.map((project) => {
                  const active = project.id === activeId;
                  const status = summaryStatus(project);
                  const versionCount = Array.isArray(project.versions)
                    ? normalizeVersions(project.versions, project.current_version).length
                    : 0;
                  const metaParts = [formatRelativeTime(project.updated_at), versionCount > 0 ? `v${versionCount}` : null].filter(Boolean);
                  return (
                    <div
                      key={project.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => onSelectProject(project.id)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          onSelectProject(project.id);
                        }
                      }}
                      className={cn(
                        'group relative flex w-full cursor-pointer items-center gap-2 rounded-lg py-1.5 pl-2.5 pr-1.5 text-left transition-colors',
                        active ? 'bg-active' : 'hover:bg-hover',
                      )}
                    >
                      {active ? (
                        <span className="absolute left-0 top-1/2 h-4 w-[2px] -translate-y-1/2 rounded-full bg-accent" />
                      ) : null}
                      <Tip label={status.label} side="right">
                        <span className="relative flex h-3 w-3 shrink-0 items-center justify-center">
                          {status.pulse ? (
                            <span className={cn('absolute h-1.5 w-1.5 animate-ping rounded-full opacity-60', status.color)} />
                          ) : null}
                          <span className={cn('relative h-1.5 w-1.5 rounded-full', status.color)} />
                        </span>
                      </Tip>
                      <div className="min-w-0 flex-1">
                        <div
                          className={cn(
                            'truncate text-[12.5px] leading-5',
                            active ? 'font-medium text-ink' : 'text-ink-2 group-hover:text-ink',
                          )}
                        >
                          {project.title || '未命名项目'}
                        </div>
                        {metaParts.length > 0 ? (
                          <div className="truncate text-[10px] leading-4 text-ink-3">{metaParts.join(' · ')}</div>
                        ) : null}
                      </div>
                      <Tip label="删除项目" side="right">
                        <button
                          type="button"
                          aria-label={`删除项目 ${project.title}`}
                          onClick={(event) => {
                            event.stopPropagation();
                            setPendingDelete(project);
                          }}
                          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink-3 opacity-0 transition-all hover:bg-danger/12 hover:text-danger focus-visible:opacity-100 group-hover:opacity-100"
                        >
                          <Trash2 size={12.5} />
                        </button>
                      </Tip>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Quick jump */}
          <div className="px-2 pb-2">
            <button
              type="button"
              onClick={onOpenAssets}
              className="flex h-8 w-full items-center gap-2 rounded-lg px-2 text-[12px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
            >
              <Library size={14} className="text-ink-3" />
              角色与资产库
              <ChevronRight size={12} className="ml-auto text-ink-3" />
            </button>
          </div>

          {/* Bottom pinned */}
          <div className="space-y-1.5 border-t border-hairline p-2.5">
            <Tip label="当前模型与消耗 · 点击打开设置" side="right">
              <button
                type="button"
                onClick={onOpenSettings}
                className="w-full rounded-xl border border-hairline bg-card/70 p-2.5 text-left transition-colors hover:border-hairline-strong hover:bg-card-2"
              >
                <div className="flex items-center gap-1.5">
                  <Cpu size={12.5} className="shrink-0 text-accent-soft" />
                  <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink-2">{modelName}</span>
                  <span
                    className={cn(
                      'h-1.5 w-1.5 shrink-0 rounded-full',
                      backendOnline === true ? 'bg-ok' : backendOnline === false ? 'bg-danger' : 'bg-ink-3 animate-pulse-soft',
                    )}
                  />
                </div>
                <div className="mt-1.5 flex items-center justify-between gap-1 font-mono text-[10px] tabular-nums text-ink-3">
                  <span>{formatTokens(tokens)} tok</span>
                  <span className="text-ink-3/60">·</span>
                  <span>{formatUsd(usd)}</span>
                  <span className="text-ink-3/60">·</span>
                  <span className={credits > 0 ? 'text-warn' : undefined}>{formatCredits(credits)}</span>
                </div>
              </button>
            </Tip>

            <button
              type="button"
              onClick={onOpenSettings}
              className="flex h-8 w-full items-center gap-2 rounded-lg px-2 text-[12px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
            >
              <Settings size={14} className="text-ink-3" />
              设置
              {isMock ? (
                <span className="ml-auto inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/12 px-1.5 py-px text-[10px] font-medium text-accent-ink">
                  模拟模式 (Mock)
                </span>
              ) : settings && !settings.has_llm_key ? (
                <span className="ml-auto inline-flex items-center gap-1 rounded-full border border-warn/25 bg-warn/10 px-1.5 py-px text-[10px] text-warn">
                  待配置密钥
                </span>
              ) : (
                <span className="ml-auto text-[10px] text-ink-3">模型 · 3D 服务 · 环境</span>
              )}
            </button>
          </div>
        </div>
      </aside>

      <ConfirmDialog
        open={Boolean(pendingDelete)}
        onOpenChange={(next) => {
          if (!next) setPendingDelete(null);
        }}
        title="删除项目"
        description={
          <>
            将永久删除「<span className="font-medium text-ink">{pendingDelete?.title ?? ''}</span>」及其{' '}
            <code className="rounded bg-code px-1 py-px font-mono text-[11px] text-ink-2">work/</code>{' '}
            工程与 Git 历史，此操作不可撤销。
          </>
        }
        confirmLabel="删除项目"
        danger
        onConfirm={async () => {
          if (!pendingDelete) return;
          await onDeleteProject(pendingDelete.id);
          setPendingDelete(null);
        }}
      />
    </>
  );
}
