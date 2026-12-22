import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import {
  Archive,
  ChevronDown,
  Download,
  ExternalLink,
  FolderCode,
  FolderOpen,
  GitBranch,
  Globe,
  Hammer,
  Library,
  Loader2,
  MonitorPlay,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Play,
  ScrollText,
  type LucideIcon,
} from 'lucide-react';
import { motion } from 'motion/react';
import type { ProjectState, WorkbenchView } from '../types';
import { cn } from '../lib/utils';
import { menuContent, menuItem } from '../lib/styles';
import { BrandMark } from './ui/BrandMark';
import { IconButton } from './ui/IconButton';
import { Tip } from './ui/Tooltip';

interface TopBarProps {
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  project: ProjectState | null;
  versionLabel: string | null;
  versionShort: string | null;
  workbenchView: WorkbenchView;
  workbenchOpen: boolean;
  onChangeView: (view: WorkbenchView) => void;
  onToggleWorkbench: () => void;
  onNativePlay: () => void;
  onOpenGodot: () => void;
  onExport: (kind: 'web' | 'source' | 'folder') => void;
  onRebuild: () => void;
  rebuilding: boolean;
  nativePlaying: boolean;
}

const VIEWS: Array<{ id: WorkbenchView; label: string; icon: LucideIcon }> = [
  { id: 'stage', label: '3D 舞台', icon: MonitorPlay },
  { id: 'assets', label: '资产库', icon: Library },
  { id: 'files', label: '工程文件', icon: FolderCode },
  { id: 'logs', label: '日志', icon: ScrollText },
];

const actionButton =
  'inline-flex h-7 items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 text-[11.5px] font-medium text-ink-2 transition-colors hover:border-hairline-strong hover:bg-card-2 hover:text-ink disabled:pointer-events-none disabled:opacity-35';

function projectStatus(project: ProjectState | null): { color: string; label: string; pulse: boolean } {
  if (!project) return { color: 'bg-ink-3', label: '未选择项目', pulse: false };
  if (project.running) return { color: 'bg-warn', label: 'Agent 执行中', pulse: true };
  if (project.pending_approval) return { color: 'bg-warn', label: '等待确认方向', pulse: false };
  if (project.last_build && project.last_build.ok === false) return { color: 'bg-danger', label: '最近构建失败', pulse: false };
  if (project.status === 'error') return { color: 'bg-danger', label: '项目异常', pulse: false };
  if (project.status === 'building') return { color: 'bg-warn', label: '正在构建', pulse: true };
  return { color: 'bg-ok', label: '就绪', pulse: false };
}

export function TopBar({
  sidebarOpen,
  onToggleSidebar,
  project,
  versionLabel,
  versionShort,
  workbenchView,
  workbenchOpen,
  onChangeView,
  onToggleWorkbench,
  onNativePlay,
  onOpenGodot,
  onExport,
  onRebuild,
  rebuilding,
  nativePlaying,
}: TopBarProps) {
  const hasProject = Boolean(project);
  const status = projectStatus(project);

  return (
    <header className="relative z-30 flex h-11 shrink-0 items-center gap-1.5 border-b border-hairline bg-sidebar/90 px-2.5 backdrop-blur-xl">
      {/* Left cluster */}
      <IconButton
        icon={sidebarOpen ? <PanelLeftClose size={15} /> : <PanelLeftOpen size={15} />}
        label={sidebarOpen ? '折叠侧栏' : '展开侧栏'}
        tooltip={sidebarOpen ? '折叠侧栏' : '展开侧栏'}
        onClick={onToggleSidebar}
      />

      <div className="flex select-none items-center gap-2 pl-1 pr-1.5">
        <BrandMark size={20} />
        <div className="flex items-baseline gap-1.5 whitespace-nowrap">
          <span className="text-[13px] font-semibold tracking-tight text-ink">造境台</span>
          <span className="text-[11.5px] font-medium tracking-wide text-ink-3">Studio</span>
        </div>
      </div>

      <span className="mx-0.5 h-4 w-px bg-hairline" />

      {project ? (
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-[12.5px] font-medium text-ink" title={project.title}>
            {project.title || '未命名项目'}
          </span>
          <span className="inline-flex h-5 shrink-0 items-center gap-1 rounded-md border border-hairline bg-card px-1.5 font-mono text-[10.5px] text-ink-2">
            <GitBranch size={10.5} className="text-ink-3" />
            {versionLabel ?? 'v0'}
            {versionShort ? <span className="text-ink-3">· {versionShort}</span> : null}
          </span>
          <Tip label={status.label} side="bottom">
            <span className="relative flex h-4 w-4 shrink-0 items-center justify-center">
              {status.pulse ? (
                <span className={cn('absolute h-1.5 w-1.5 animate-ping rounded-full opacity-60', status.color)} />
              ) : null}
              <span className={cn('relative h-1.5 w-1.5 rounded-full', status.color)} />
            </span>
          </Tip>
        </div>
      ) : (
        <span className="truncate text-[12px] text-ink-3">新项目 · 等待灵感</span>
      )}

      {/* Right cluster */}
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        {/* Workbench switcher */}
        <div className="flex items-center rounded-lg border border-hairline bg-card/80 p-0.5">
          {VIEWS.map((view) => {
            const Icon = view.icon;
            const active = workbenchOpen && workbenchView === view.id;
            return (
              <button
                key={view.id}
                type="button"
                onClick={() => onChangeView(view.id)}
                className={cn(
                  'relative inline-flex h-[26px] items-center gap-1.5 rounded-md px-2 text-[11.5px] font-medium transition-colors',
                  active ? 'text-ink' : 'text-ink-3 hover:text-ink-2',
                )}
              >
                {active ? (
                  <motion.span
                    layoutId="workbench-view-indicator"
                    transition={{ type: 'spring', stiffness: 520, damping: 40 }}
                    className="absolute inset-0 rounded-md border border-hairline bg-active shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]"
                  />
                ) : null}
                <Icon size={12.5} className="relative" />
                <span className="relative whitespace-nowrap">{view.label}</span>
              </button>
            );
          })}
        </div>

        <IconButton
          icon={workbenchOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
          label={workbenchOpen ? '收起工作台' : '展开工作台'}
          tooltip={workbenchOpen ? '收起工作台' : '展开工作台'}
          onClick={onToggleWorkbench}
        />

        <span className="mx-0.5 h-4 w-px bg-hairline" />

        {/* Actions */}
        <Tip label={hasProject ? '用本地 Godot 窗口极速试玩当前工程' : '请先选择或新建项目'} side="bottom">
          <button
            type="button"
            onClick={onNativePlay}
            disabled={!hasProject || nativePlaying}
            className={actionButton}
          >
            {nativePlaying ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
            原生试玩
          </button>
        </Tip>

        <Tip label={hasProject ? '在 Godot 4.4.1 编辑器中打开 work/project.godot' : '请先选择或新建项目'} side="bottom">
          <button type="button" onClick={onOpenGodot} disabled={!hasProject} className={actionButton}>
            <ExternalLink size={12} />
            Godot 打开
          </button>
        </Tip>

        <DropdownMenu.Root>
          <DropdownMenu.Trigger asChild>
            <button type="button" disabled={!hasProject} className={actionButton}>
              <Download size={12} />
              导出
              <ChevronDown size={11} className="-mr-0.5 opacity-70" />
            </button>
          </DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content align="end" sideOffset={6} collisionPadding={8} className={cn(menuContent, 'min-w-[200px]')}>
              <DropdownMenu.Item className={menuItem} onSelect={() => onExport('web')}>
                <Globe size={13} className="text-ink-3" />
                导出 Web ZIP
                <span className="ml-auto text-[10px] text-ink-3">可独立部署</span>
              </DropdownMenu.Item>
              <DropdownMenu.Item className={menuItem} onSelect={() => onExport('source')}>
                <Archive size={13} className="text-ink-3" />
                导出源码 ZIP
                <span className="ml-auto text-[10px] text-ink-3">Godot 工程</span>
              </DropdownMenu.Item>
              <DropdownMenu.Separator className="my-1 h-px bg-hairline" />
              <DropdownMenu.Item className={menuItem} onSelect={() => onExport('folder')}>
                <FolderOpen size={13} className="text-ink-3" />
                打开工程文件夹
              </DropdownMenu.Item>
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>

        <Tip label={hasProject ? '重新导入并构建当前 work/ 工程' : '请先选择或新建项目'} side="bottom">
          <button
            type="button"
            onClick={onRebuild}
            disabled={!hasProject || rebuilding}
            className={actionButton}
          >
            {rebuilding ? <Loader2 size={12} className="animate-spin" /> : <Hammer size={12} />}
            {rebuilding ? '构建中' : '重构'}
          </button>
        </Tip>
      </div>
    </header>
  );
}
