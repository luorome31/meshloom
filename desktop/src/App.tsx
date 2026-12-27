import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import {
  Check,
  Copy,
  FolderClosed,
  Loader2,
  RefreshCw,
  Sparkles,
  Square,
} from 'lucide-react';
import type {
  AssetItem,
  BuildState,
  CostInfo,
  CreateProjectPayload,
  HealthResponse,
  LiveTurn,
  ProjectState,
  ProjectSummary,
  SettingsResponse,
  StarterKit,
  StudioEvent,
  ThemeMode,
  ToastItem,
  UiMessage,
  UiToolStep,
  WorkbenchView,
} from './types';
import { EMPTY_LIVE_TURN } from './types';
import {
  api,
  downloadFile,
  errorMessage,
  exportZipUrl,
  stripDataUrl,
  subscribeProjectEvents,
  DEFAULT_PREVIEW_BASE,
} from './lib/api';
import {
  appendLiveText,
  appendLiveToolStart,
  applyLiveToolEnd,
  assetCategoryLabel,
  assetDisplayName,
  assetThumbnail,
  asRecord,
  buildStateFromProject,
  formatCredits,
  formatModelDisplayName,
  formatTokens,
  formatUsd,
  liveBlocksText,
  normalizeMessages,
  normalizePitchCard,
  normalizeVersions,
  toStringArray,
} from './lib/format';
import {
  clamp,
  cn,
  copyText,
  nid,
  readStorage,
  truncate,
  writeStorage,
} from './lib/utils';
import { TopBar } from './components/TopBar';
import { Sidebar } from './components/Sidebar';
import { NewProjectEmpty } from './components/chat/NewProjectEmpty';
import { ChatThread } from './components/chat/ChatThread';
import { Composer, type ComposerProps, type ReferenceImage } from './components/chat/Composer';
import { Workbench } from './components/workbench/Workbench';
import { SettingsModal } from './components/SettingsModal';
import { Toasts } from './components/ui/Toasts';
import { ImageLightbox } from './components/ui/ImageLightbox';
import { TooltipProvider } from './components/ui/Tooltip';

const STAGE_FALLBACK_LABELS: Record<string, string> = {
  thinking: 'Agent 思考中…',
  building: 'Godot 构建与视觉自检中…',
  awaiting_approval: '等待你确认方案…',
  idle: '空闲',
};

const ACTIVE_PROJECT_KEY = 'meshloom.activeProjectId';
const SIDEBAR_WIDTH = 240;
const WORKBENCH_MIN_WIDTH = 380;
const WORKBENCH_SEPARATOR = 5;
const CENTER_MIN_WIDTH = 400;

function clampWorkbenchWidth(width: number, viewport: number, sidebarVisible: boolean): number {
  const sidebar = sidebarVisible ? SIDEBAR_WIDTH : 0;
  const available = viewport - sidebar - WORKBENCH_SEPARATOR - CENTER_MIN_WIDTH;
  const max = Math.max(
    WORKBENCH_MIN_WIDTH,
    Math.min(Math.round(viewport * 0.72), available),
  );
  return Math.round(clamp(width, WORKBENCH_MIN_WIDTH, max));
}

function stageText(ev: { stage?: string; label?: string; message?: string }): string | null {
  const stage = ev.stage ?? '';
  if (stage && STAGE_FALLBACK_LABELS[stage]) return STAGE_FALLBACK_LABELS[stage];
  return ev.label ?? ev.message ?? (stage || null);
}

export function App() {
  /* ── Backend data ─────────────────────────────────────────────────────── */
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [assetsLoading, setAssetsLoading] = useState(false);
  const [starters, setStarters] = useState<StarterKit[]>([]);
  const [startersLoading, setStartersLoading] = useState(false);
  const [startersError, setStartersError] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);

  /* ── Selection & layout ───────────────────────────────────────────────── */
  const [activeId, setActiveId] = useState<string | null>(null);
  const [project, setProject] = useState<ProjectState | null>(null);
  const [projectLoading, setProjectLoading] = useState(false);
  const [theme, setTheme] = useState<ThemeMode>(() => readStorage<ThemeMode>('studio.theme', 'dark'));
  const [viewportWidth, setViewportWidth] = useState<number>(() => window.innerWidth);
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(() => readStorage('studio.sidebarOpen', true));
  const [workbenchOpen, setWorkbenchOpen] = useState<boolean>(() => readStorage('studio.workbenchOpen', true));
  const [workbenchView, setWorkbenchView] = useState<WorkbenchView>(() =>
    readStorage<WorkbenchView>('studio.workbenchView', 'stage'),
  );
  const [workbenchWidth, setWorkbenchWidth] = useState<number>(() => {
    const initialView = readStorage<WorkbenchView>('studio.workbenchView', 'stage');
    const initialOpen = readStorage('studio.workbenchOpen', true);
    const initialSidebar = readStorage('studio.sidebarOpen', true);
    const initialViewport = window.innerWidth;
    const initialShowWorkbench = initialOpen && initialView === 'assets';
    const initialSidebarVisible = initialSidebar && !(initialViewport < 1220 && initialShowWorkbench);
    return clampWorkbenchWidth(
      readStorage('studio.workbenchWidth', 620),
      initialViewport,
      initialSidebarVisible,
    );
  });
  const [resizing, setResizing] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  /* ── Composer ─────────────────────────────────────────────────────────── */
  const [draft, setDraft] = useState('');
  const [attachedAssets, setAttachedAssets] = useState<AssetItem[]>([]);
  const [refImage, setRefImage] = useState<ReferenceImage | null>(null);
  const [selectedStarterId, setSelectedStarterId] = useState<string | null>(null);
  const [launchingStarterId, setLaunchingStarterId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);

  /* ── Agent run stream ─────────────────────────────────────────────────── */
  const [live, setLive] = useState<LiveTurn>(EMPTY_LIVE_TURN);
  const [optimistic, setOptimistic] = useState<UiMessage[]>([]);
  const [traceOverrides, setTraceOverrides] = useState<Record<string, UiToolStep[]>>({});
  const [streamArmed, setStreamArmed] = useState(false);
  const [sseConnected, setSseConnected] = useState(false);

  /* ── Workbench & misc ─────────────────────────────────────────────────── */
  const [previewNonce, setPreviewNonce] = useState(() => Date.now());
  const [refreshKey, setRefreshKey] = useState(0);
  const [rebuilding, setRebuilding] = useState(false);
  const [nativePlaying, setNativePlaying] = useState(false);
  const [lightbox, setLightbox] = useState<{ src: string; title: string } | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [copiedPath, setCopiedPath] = useState(false);

  /* ── Refs ─────────────────────────────────────────────────────────────── */
  const activeIdRef = useRef<string | null>(null);
  const projectRef = useRef<ProjectState | null>(null);
  const liveRef = useRef<LiveTurn>(EMPTY_LIVE_TURN);
  const assetsRef = useRef<AssetItem[]>([]);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const quickSendRef = useRef(false);
  projectRef.current = project;
  liveRef.current = live;
  assetsRef.current = assets;

  /* ── Toast helper ─────────────────────────────────────────────────────── */
  const toast = useCallback((message: string, kind: ToastItem['kind'] = 'info') => {
    const id = nid('toast');
    setToasts((prev) => [...prev.slice(-3), { id, kind, message }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 4200);
  }, []);
  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  /* ── Derived layout ───────────────────────────────────────────────────── */
  const showWorkbench = workbenchOpen && (activeId !== null || workbenchView === 'assets');
  const compactViewport = viewportWidth < 1220;
  const sidebarVisible = sidebarOpen && !(compactViewport && showWorkbench);
  const displayWorkbenchWidth = clampWorkbenchWidth(workbenchWidth, viewportWidth, sidebarVisible);

  useEffect(() => {
    if (compactViewport && showWorkbench && sidebarOpen) setSidebarOpen(false);
  }, [compactViewport, showWorkbench, sidebarOpen]);

  useEffect(() => {
    setWorkbenchWidth((width) => clampWorkbenchWidth(width, viewportWidth, sidebarVisible));
  }, [viewportWidth, sidebarVisible]);

  /* ── Theme & layout persistence ───────────────────────────────────────── */
  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('light', theme === 'light');
    root.classList.toggle('dark', theme !== 'light');
    root.style.colorScheme = theme;
    writeStorage('studio.theme', theme);
  }, [theme]);

  useEffect(() => {
    writeStorage('studio.sidebarOpen', sidebarOpen);
  }, [sidebarOpen]);
  useEffect(() => {
    writeStorage('studio.workbenchOpen', workbenchOpen);
  }, [workbenchOpen]);
  useEffect(() => {
    writeStorage('studio.workbenchView', workbenchView);
  }, [workbenchView]);
  useEffect(() => {
    writeStorage('studio.workbenchWidth', workbenchWidth);
  }, [workbenchWidth]);

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  /* ── Data loaders ─────────────────────────────────────────────────────── */
  const loadAssets = useCallback(
    async (silent = false) => {
      if (!silent) setAssetsLoading(true);
      try {
        const list = await api.listAssets();
        setAssets(list);
      } catch (err) {
        if (!silent) toast(`素材库加载失败：${errorMessage(err)}`, 'error');
      } finally {
        if (!silent) setAssetsLoading(false);
      }
    },
    [toast],
  );

  const loadStarters = useCallback(async () => {
    setStartersLoading(true);
    setStartersError(null);
    try {
      setStarters(await api.listStarters());
    } catch (err) {
      setStartersError(errorMessage(err));
    } finally {
      setStartersLoading(false);
    }
  }, []);

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    try {
      setProjects(await api.listProjects());
    } catch (err) {
      toast(`项目列表加载失败：${errorMessage(err)}`, 'error');
    } finally {
      setProjectsLoading(false);
    }
  }, [toast]);

  // Initial backend handshake + data load, retrying quietly until the sidecar is ready.
  useEffect(() => {
    let cancelled = false;
    let timer: number | null = null;
    let loaded = false;

    const attempt = async () => {
      try {
        const h = await api.health();
        if (cancelled) return;
        setHealth(h);
        setBackendOnline(true);
        if (loaded) return;
        loaded = true;
        void loadAssets();
        void loadStarters();
        void loadProjects();
        api
          .getSettings()
          .then((s) => {
            if (cancelled) return;
            setSettings(s);
            if (s.theme === 'light' || s.theme === 'dark') {
              setTheme(s.theme);
            }
          })
          .catch(() => undefined);
      } catch {
        if (cancelled) return;
        setBackendOnline(false);
        timer = window.setTimeout(() => {
          if (!cancelled) void attempt();
        }, 2500);
      }
    };
    void attempt();
    return () => {
      cancelled = true;
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [loadAssets, loadStarters, loadProjects]);

  /* ── Project state helpers ────────────────────────────────────────────── */
  const mergeProjectSummary = useCallback((state: ProjectState) => {
    setProjects((prev) => {
      const summary: ProjectSummary = {
        id: state.id,
        title: state.title,
        created_at: state.created_at,
        updated_at: state.updated_at,
        status: state.status,
        running: state.running,
        pending_approval: state.pending_approval,
        preview_url: state.preview_url,
        screenshot_url: state.screenshot_url,
        current_version: state.current_version,
        cost: state.cost,
        versions: state.versions,
        message_count: Array.isArray(state.messages) ? state.messages.length : undefined,
      };
      const exists = prev.some((item) => item.id === state.id);
      const next = exists
        ? prev.map((item) => (item.id === state.id ? { ...item, ...summary } : item))
        : [summary, ...prev];
      next.sort((a, b) => (Date.parse(b.updated_at ?? '') || 0) - (Date.parse(a.updated_at ?? '') || 0));
      return next;
    });
  }, []);

  const refreshProject = useCallback(
    async (pid?: string, opts?: { silent?: boolean }): Promise<ProjectState | null> => {
      const id = pid ?? activeIdRef.current;
      if (!id) return null;
      try {
        const state = await api.getProject(id);
        if (activeIdRef.current !== id) return state;
        setProject(state);
        mergeProjectSummary(state);
        const persisted = normalizeMessages(state.messages, assetsRef.current);
        const persistedUsers = persisted.filter((m) => m.role === 'user');
        setOptimistic((prev) =>
          prev.length === 0
            ? prev
            : prev.filter((opt) => !persistedUsers.some((pm) => pm.text.trim() === opt.text.trim())),
        );

        const curLive = liveRef.current;
        let nextLive: LiveTurn | null = null;
        if (!state.running && !state.pending_approval) {
          setStreamArmed(false);
          if (curLive.running) nextLive = { ...curLive, running: false, stage: null };
        }
        const candidate = nextLive ?? curLive;
        const awaiting = Boolean(
          candidate.doneStatus && /await|approval|pending|paused/i.test(candidate.doneStatus),
        );
        if (!candidate.running && !awaiting) {
          const liveNorm = liveBlocksText(candidate.blocks).replace(/\s+/g, '');
          const squash = (value: string) => value.replace(/\s+/g, '');
          const assistantMsgs = persisted.filter((m) => m.role === 'assistant' && m.text.trim());
          if (liveNorm) {
            const matched = [...assistantMsgs]
              .reverse()
              .find((m) => {
                const t = squash(m.text);
                return t === liveNorm || t.includes(liveNorm) || (t.length > 16 && liveNorm.includes(t));
              });
            if (matched) {
              const toolSteps = candidate.blocks.flatMap((block) => (block.kind === 'tools' ? block.steps : []));
              if (toolSteps.length > 0) {
                const key = `${id}:${matched.id}`;
                setTraceOverrides((map) => (map[key] ? map : { ...map, [key]: toolSteps }));
              }
              nextLive = EMPTY_LIVE_TURN;
            }
          }
          if (
            nextLive === null &&
            !liveNorm &&
            candidate.blocks.length === 0 &&
            !candidate.error &&
            !candidate.doneMessage
          ) {
            nextLive = EMPTY_LIVE_TURN;
          }
        }
        if (nextLive) setLive(nextLive);
        return state;
      } catch (err) {
        if (!opts?.silent) toast(`刷新项目失败：${errorMessage(err)}`, 'error');
        return null;
      }
    },
    [mergeProjectSummary, toast],
  );
  const refreshProjectRef = useRef(refreshProject);
  refreshProjectRef.current = refreshProject;
  const loadProjectsRef = useRef(loadProjects);
  loadProjectsRef.current = loadProjects;

  /* ── SSE event handling ───────────────────────────────────────────────── */
  const handleEvent = useCallback(
    (ev: StudioEvent) => {
      const pid = activeIdRef.current;
      if (!pid) return;

      switch (ev.type) {
        case 'run_start': {
          setStopping(false);
          setLive({
            running: true,
            runId: ev.run_id ?? null,
            stage: 'Agent 已启动，正在规划…',
            blocks: [],
            error: null,
            doneStatus: null,
            doneMessage: null,
            startedAt: Date.now(),
          });
          window.setTimeout(() => {
            void refreshProjectRef.current(pid, { silent: true });
          }, 220);
          break;
        }
        case 'status': {
          const text = stageText(ev);
          const stage = ev.stage ?? '';
          setLive((prev) => ({
            ...prev,
            running: true,
            stage: text ?? prev.stage,
            blocks:
              stage && stage !== 'awaiting_approval'
                ? prev.blocks.map((block) =>
                    block.kind === 'pitch' && !block.resolved
                      ? { ...block, resolved: 'approved' as const }
                      : block,
                  )
                : prev.blocks,
          }));
          break;
        }
        case 'assistant_delta': {
          const text = ev.text ?? '';
          if (!text) break;
          setLive((prev) => ({ ...prev, running: true, blocks: appendLiveText(prev.blocks, text) }));
          break;
        }
        case 'tool_start': {
          setLive((prev) => ({
            ...prev,
            running: true,
            blocks: appendLiveToolStart(prev.blocks, ev),
          }));
          break;
        }
        case 'tool_end': {
          setLive((prev) => {
            let blocks = applyLiveToolEnd(prev.blocks, ev);
            const dataRec = asRecord(ev.data);
            if (ev.name === 'propose_plan' && dataRec && typeof dataRec.approved === 'boolean') {
              const resolved = dataRec.approved ? ('approved' as const) : ('feedback' as const);
              blocks = blocks.map((block) =>
                block.kind === 'pitch' && !block.resolved ? { ...block, resolved } : block,
              );
            }
            return { ...prev, blocks };
          });
          break;
        }
        case 'pitch_card': {
          const card = normalizePitchCard(ev);
          if (!card) break;
          const formalTitle =
            card.title && card.title.trim() && card.title.trim() !== '新游戏方案'
              ? card.title.trim().slice(0, 80)
              : null;
          setLive((prev) => ({
            ...prev,
            blocks: [...prev.blocks, { kind: 'pitch', id: nid('blk'), card }],
            stage: card.requires_approval ? '等待你确认方案…' : prev.stage,
          }));
          const shouldSyncTitle = Boolean(
            formalTitle && !projectRef.current?.current_version,
          );
          if (card.requires_approval || shouldSyncTitle) {
            setProject((prev) =>
              prev && prev.id === pid
                ? {
                    ...prev,
                    ...(shouldSyncTitle && formalTitle ? { title: formalTitle } : {}),
                    ...(card.requires_approval ? { pending_approval: card } : {}),
                  }
                : prev,
            );
          }
          if (shouldSyncTitle && formalTitle) {
            setProjects((prev) =>
              prev.map((item) => (item.id === pid ? { ...item, title: formalTitle } : item)),
            );
          }
          break;
        }
        case 'build_update': {
          const errors = toStringArray(ev.errors);
          const ok = ev.ok === true;
          const webReady = ev.web_ready === true;
          const version = ev.version !== undefined && ev.version !== null ? String(ev.version) : null;
          setProject((prev) => {
            if (!prev || prev.id !== pid) return prev;
            const prevBuild = asRecord(prev.last_build) ?? {};
            return {
              ...prev,
              last_build: {
                ...prevBuild,
                ok,
                web_ready: webReady,
                errors,
                version,
                preview_url: ev.preview_url ?? null,
                screenshot_url: ev.screenshot_url ?? null,
              },
              preview_url: ev.preview_url ?? prev.preview_url ?? null,
              screenshot_url: ev.screenshot_url ?? prev.screenshot_url ?? null,
              current_version: version ?? prev.current_version,
              status: ok ? 'ready' : prev.status,
            };
          });
          if (webReady) setPreviewNonce(Date.now());
          setRefreshKey((key) => key + 1);
          window.setTimeout(() => {
            void refreshProjectRef.current(pid, { silent: true });
            void loadProjectsRef.current();
          }, 320);
          break;
        }
        case 'cost_update': {
          setProject((prev) => {
            if (!prev || prev.id !== pid) return prev;
            const cost: CostInfo = {
              ...(prev.cost ?? {}),
              ...(ev.llm_tokens !== undefined ? { llm_tokens: ev.llm_tokens } : {}),
              ...(ev.llm_usd_est !== undefined ? { llm_usd_est: ev.llm_usd_est } : {}),
              ...(ev.meshy_credits !== undefined ? { meshy_credits: ev.meshy_credits } : {}),
            };
            return { ...prev, cost };
          });
          break;
        }
        case 'run_done': {
          setStopping(false);
          setLive((prev) => ({
            ...prev,
            running: false,
            stage: null,
            doneStatus: ev.status ?? 'completed',
            doneMessage: ev.message ?? null,
          }));
          window.setTimeout(() => {
            void refreshProjectRef.current(pid, { silent: true });
            void loadProjectsRef.current();
          }, 350);
          break;
        }
        case 'error': {
          setStopping(false);
          const detail = ev.detail ?? 'Agent 执行出错';
          setLive((prev) => ({ ...prev, running: false, stage: null, error: detail }));
          toast(detail, 'error');
          break;
        }
      }
    },
    [toast],
  );

  // Stream only while a run may be active — avoids replaying finished runs on project open.
  const shouldStream = Boolean(activeId) && Boolean(project?.running || project?.pending_approval || streamArmed);
  useEffect(() => {
    if (!activeId || !shouldStream) {
      setSseConnected(false);
      return;
    }
    const pid = activeId;
    const close = subscribeProjectEvents(pid, {
      onEvent: handleEvent,
      onOpen: () => {
        setSseConnected(true);
        void refreshProjectRef.current(pid, { silent: true });
      },
      onDisconnected: () => setSseConnected(false),
    });
    return () => {
      close();
      setSseConnected(false);
    };
  }, [activeId, shouldStream, handleEvent]);

  /* ── Selection ────────────────────────────────────────────────────────── */
  const openCreatedProject = useCallback(
    (created: ProjectState, opts?: { stage?: boolean }) => {
      activeIdRef.current = created.id;
      setActiveId(created.id);
      writeStorage(ACTIVE_PROJECT_KEY, created.id);
      setProject(created);
      setProjectLoading(false);
      mergeProjectSummary(created);
      setDraft('');
      setAttachedAssets([]);
      setRefImage(null);
      setSelectedStarterId(null);
      setOptimistic([]);
      setTraceOverrides({});
      setStopping(false);
      setPreviewNonce(Date.now());
      setRefreshKey((key) => key + 1);
      setWorkbenchOpen(true);
      if (opts?.stage) setWorkbenchView('stage');
    },
    [mergeProjectSummary],
  );

  const selectProject = useCallback(
    async (id: string) => {
      if (activeIdRef.current === id) return;
      const wasHome = activeIdRef.current === null;
      activeIdRef.current = id;
      setActiveId(id);
      writeStorage(ACTIVE_PROJECT_KEY, id);
      setWorkbenchOpen(true);
      if (wasHome) setWorkbenchView('stage');
      setProject(null);
      setProjectLoading(true);
      setLive(EMPTY_LIVE_TURN);
      setOptimistic([]);
      setTraceOverrides({});
      setStreamArmed(false);
      setSseConnected(false);
      setDraft('');
      setAttachedAssets([]);
      setRefImage(null);
      setSelectedStarterId(null);
      setStopping(false);
      setCopiedPath(false);
      try {
        const state = await api.getProject(id);
        if (activeIdRef.current !== id) return;
        setProject(state);
        setPreviewNonce(Date.now());
        setRefreshKey((key) => key + 1);
        if (state.running || state.pending_approval) {
          setLive({
            ...EMPTY_LIVE_TURN,
            running: true,
            stage: '正在同步 Agent 运行状态…',
            startedAt: Date.now(),
          });
        }
        mergeProjectSummary(state);
      } catch (err) {
        if (activeIdRef.current !== id) return;
        toast(`加载项目失败：${errorMessage(err)}`, 'error');
        activeIdRef.current = null;
        setActiveId(null);
      } finally {
        if (activeIdRef.current === id) setProjectLoading(false);
      }
    },
    [mergeProjectSummary, toast],
  );

  const goNewProject = useCallback(() => {
    activeIdRef.current = null;
    setActiveId(null);
    writeStorage(ACTIVE_PROJECT_KEY, null);
    setProject(null);
    setProjectLoading(false);
    setLive(EMPTY_LIVE_TURN);
    setOptimistic([]);
    setTraceOverrides({});
    setStreamArmed(false);
    setSseConnected(false);
    setDraft('');
    setAttachedAssets([]);
    setRefImage(null);
    setSelectedStarterId(null);
    setStopping(false);
  }, []);

  // Restore last opened project once the project list is ready.
  const restoredRef = useRef(false);
  useEffect(() => {
    if (restoredRef.current || backendOnline !== true || projectsLoading) return;
    restoredRef.current = true;
    if (activeIdRef.current) return;
    if (projects.length === 0) return;
    const stored = readStorage<string | null>(ACTIVE_PROJECT_KEY, null);
    if (stored && projects.some((item) => item.id === stored)) {
      void selectProject(stored);
    } else if (stored) {
      writeStorage(ACTIVE_PROJECT_KEY, null);
    }
  }, [backendOnline, projects, projectsLoading, selectProject]);

  /* ── Send / stop / approve ────────────────────────────────────────────── */
  const handleSend = useCallback(async () => {
    if (sending) return;
    const text = draft.trim();
    const image = refImage;
    const assetsToSend = attachedAssets;
    const starterId = selectedStarterId;
    const pid = activeIdRef.current;
    const hasContent = Boolean(text || image || assetsToSend.length > 0);
    const assetIds = assetsToSend.map((asset) => asset.id);

    if (!pid) {
      const starter = starterId ? starters.find((item) => item.id === starterId) ?? null : null;
      if (!hasContent && !starter) return;
      const directStarter = Boolean(starter && !hasContent);
      const prompt = directStarter
        ? ''
        : text ||
          (starter
            ? `基于「${starter.title}」模板，帮我搭建一个可玩的 3D 场景。`
            : '参考这张图片，帮我搭建一个可玩的 3D 场景。');
      const titleSource = text ? text.split('\n')[0] : starter ? starter.title : '图像灵感';
      const payload: CreateProjectPayload = { title: truncate(titleSource, 26) };
      if (prompt) payload.prompt = prompt;
      if (starter) payload.starter_id = starter.id;
      if (assetIds.length > 0) payload.asset_ids = assetIds;
      if (image) payload.reference_image_b64 = stripDataUrl(image.dataUrl);

      setSending(true);
      try {
        const created = await api.createProject(payload);
        const newId = created.id;
        openCreatedProject(created, { stage: true });
        void loadProjectsRef.current();
        if (directStarter) {
          setLive(EMPTY_LIVE_TURN);
        } else {
          setLive({
            ...EMPTY_LIVE_TURN,
            running: true,
            stage: '正在唤醒 Agent…',
            startedAt: Date.now(),
          });
          try {
            // The reference image is already stored as the project's reference_image by
            // POST /api/projects, so we omit image_b64 here to avoid duplicating the prompt message.
            await api.chat(newId, { message: prompt, asset_ids: assetIds });
            setStreamArmed(true);
          } catch (err) {
            setLive(EMPTY_LIVE_TURN);
            toast(`启动 Agent 失败：${errorMessage(err)}`, 'error');
          }
        }
      } catch (err) {
        toast(`创建项目失败：${errorMessage(err)}`, 'error');
      } finally {
        setSending(false);
      }
      return;
    }

    if (!hasContent) return;
    const message =
      text || (image ? '请参考这张图片。' : '请参考我引用的素材，帮我搭建一个可玩的场景。');
    const optimisticMsg: UiMessage = {
      id: nid('opt'),
      role: 'user',
      text: message,
      imageUrl: image?.dataUrl,
      assets: assetsToSend.map((asset) => ({
        id: asset.id,
        name: assetDisplayName(asset),
        thumbnailUrl: assetThumbnail(asset),
        category: assetCategoryLabel(asset),
      })),
      tools: [],
    };

    setSending(true);
    try {
      await api.chat(pid, {
        message,
        ...(image ? { image_b64: stripDataUrl(image.dataUrl) } : {}),
        ...(assetIds.length > 0 ? { asset_ids: assetIds } : {}),
      });
      setOptimistic((prev) => [...prev, optimisticMsg]);
      setDraft('');
      setAttachedAssets([]);
      setRefImage(null);
      setStreamArmed(true);
      setLive((prev) =>
        prev.running
          ? prev
          : { ...EMPTY_LIVE_TURN, running: true, stage: '正在唤醒 Agent…', startedAt: Date.now() },
      );
    } catch (err) {
      toast(`发送失败：${errorMessage(err)}`, 'error');
    } finally {
      setSending(false);
    }
  }, [attachedAssets, draft, openCreatedProject, refImage, selectedStarterId, sending, starters, toast]);

  // One-click starter launch: create + open the starter project directly (no approval loop).
  // If the user already typed a prompt, keep it as a follow-up customization request.
  const handleLaunchStarter = useCallback(
    async (starterId: string) => {
      if (sending || launchingStarterId) return;
      const starter = starters.find((item) => item.id === starterId) ?? null;
      if (!starter) return;
      const text = draft.trim();
      const image = refImage;
      const assetsToSend = attachedAssets;
      const assetIds = assetsToSend.map((asset) => asset.id);
      const hasDraft = Boolean(text || image || assetsToSend.length > 0);
      const followUp =
        text ||
        (hasDraft ? `基于「${starter.title}」模板，按我的参考内容继续调整。` : '');
      const titleSource = text ? text.split('\n')[0] : starter.title;
      const payload: CreateProjectPayload = {
        title: truncate(titleSource, 26),
        starter_id: starter.id,
      };
      if (hasDraft) payload.prompt = followUp;
      if (assetIds.length > 0) payload.asset_ids = assetIds;
      if (image) payload.reference_image_b64 = stripDataUrl(image.dataUrl);

      setLaunchingStarterId(starter.id);
      try {
        const created = await api.createProject(payload);
        openCreatedProject(created, { stage: true });
        void loadProjectsRef.current();
        if (hasDraft) {
          setLive({
            ...EMPTY_LIVE_TURN,
            running: true,
            stage: '正在唤醒 Agent…',
            startedAt: Date.now(),
          });
          try {
            await api.chat(created.id, { message: followUp, asset_ids: assetIds });
            setStreamArmed(true);
          } catch (err) {
            setLive(EMPTY_LIVE_TURN);
            toast(`启动 Agent 失败：${errorMessage(err)}`, 'error');
          }
        } else {
          setLive(EMPTY_LIVE_TURN);
        }
      } catch (err) {
        toast(`打开模板失败：${errorMessage(err)}`, 'error');
      } finally {
        setLaunchingStarterId(null);
      }
    },
    [attachedAssets, draft, launchingStarterId, openCreatedProject, refImage, sending, starters, toast],
  );

  // One-click follow-up prompt from suggestion pills after a successful build.
  const handleQuickPrompt = useCallback(
    async (text: string) => {
      const clean = text.trim();
      const pid = activeIdRef.current;
      if (!clean || !pid || sending || quickSendRef.current || liveRef.current.running) return;
      quickSendRef.current = true;
      const optimisticMsg: UiMessage = {
        id: nid('opt'),
        role: 'user',
        text: clean,
        assets: [],
        tools: [],
      };
      setSending(true);
      try {
        await api.chat(pid, { message: clean });
        setOptimistic((prev) => [...prev, optimisticMsg]);
        setStreamArmed(true);
        setLive((prev) =>
          prev.running ? prev : { ...EMPTY_LIVE_TURN, running: true, stage: '正在唤醒 Agent…', startedAt: Date.now() },
        );
      } catch (err) {
        toast(`发送失败：${errorMessage(err)}`, 'error');
      } finally {
        quickSendRef.current = false;
        setSending(false);
      }
    },
    [sending, toast],
  );

  const handleStop = useCallback(async () => {
    const pid = activeIdRef.current;
    if (!pid || stopping) return;
    setStopping(true);
    try {
      const res = (await api.stop(pid)) as { stopped?: boolean } | null;
      toast('已请求停止当前任务', 'info');
      if (res && res.stopped === false) {
        setStopping(false);
        setLive((prev) => ({ ...prev, running: false, stage: null }));
        void refreshProjectRef.current(pid, { silent: true });
      }
    } catch (err) {
      setStopping(false);
      toast(`停止失败：${errorMessage(err)}`, 'error');
    }
  }, [stopping, toast]);

  const handleApprove = useCallback(
    async (payload: { approved: boolean; feedback?: string; selectedFlavor?: string }) => {
      const pid = activeIdRef.current;
      if (!pid) throw new Error('当前没有活动项目');
      await api.approve(pid, {
        approved: payload.approved,
        feedback: payload.feedback,
        selected_flavor: payload.selectedFlavor,
      });
      setProject((prev) => (prev && prev.id === pid ? { ...prev, pending_approval: null } : prev));
      setLive((prev) => ({
        ...prev,
        running: payload.approved ? true : prev.running,
        stage: payload.approved ? '已确认方向，正在搭建…' : '已发送调整意见，等待 Agent 重新规划…',
        blocks: prev.blocks.map((block) =>
          block.kind === 'pitch' && !block.resolved
            ? {
                ...block,
                resolved: payload.approved ? ('approved' as const) : ('feedback' as const),
                feedback: payload.feedback,
              }
            : block,
        ),
      }));
      setStreamArmed(true);
      window.setTimeout(() => {
        void refreshProjectRef.current(pid, { silent: true });
      }, 250);
    },
    [],
  );

  /* ── Workbench actions ────────────────────────────────────────────────── */
  const handleReloadPreview = useCallback(() => {
    setPreviewNonce(Date.now());
  }, []);

  const handleNativePlay = useCallback(async () => {
    const pid = activeIdRef.current;
    if (!pid || nativePlaying) return;
    setNativePlaying(true);
    try {
      const res = asRecord(await api.nativePlay(pid));
      const ok = !res || res.ok !== false;
      if (ok) {
        toast('已启动本地 Godot 极速试玩窗口', 'success');
      } else {
        toast(`启动试玩失败：${String(res?.detail ?? res?.error ?? '未知错误')}`, 'error');
      }
    } catch (err) {
      toast(`启动试玩失败：${errorMessage(err)}`, 'error');
    } finally {
      setNativePlaying(false);
    }
  }, [nativePlaying, toast]);

  const handleOpenGodot = useCallback(async () => {
    const pid = activeIdRef.current;
    if (!pid) return;
    try {
      const res = asRecord(await api.openGodot(pid));
      if (res && res.ok === false) {
        toast(`打开 Godot 失败：${String(res.detail ?? res.error ?? '未知错误')}`, 'error');
      } else {
        toast('已在 Godot 编辑器中打开工程', 'success');
      }
    } catch (err) {
      toast(`打开 Godot 失败：${errorMessage(err)}`, 'error');
    }
  }, [toast]);

  const handleExport = useCallback(
    async (kind: 'web' | 'source' | 'folder') => {
      const pid = activeIdRef.current;
      if (!pid) return;
      if (kind === 'folder') {
        const workdir = projectRef.current?.workdir || '';
        const fallbackCopy = async (reason: string) => {
          if (workdir && (await copyText(workdir))) {
            toast(`无法直接打开文件夹（${reason}），已复制工程路径到剪贴板`, 'info');
          } else {
            toast(`打开文件夹失败：${reason}`, 'error');
          }
        };
        try {
          const res = asRecord(await api.openFolder(pid));
          if (res && res.ok === false) {
            await fallbackCopy(String(res.detail ?? res.error ?? '系统未提供文件管理器'));
          } else {
            toast('已打开工程文件夹', 'success');
          }
        } catch (err) {
          await fallbackCopy(errorMessage(err));
        }
        return;
      }
      const title = (projectRef.current?.title || 'project').replace(/[\\/:*?"<>|\s]+/g, '_') || 'project';
      downloadFile(exportZipUrl(pid, kind), `${title}-${kind}.zip`);
      toast(kind === 'web' ? '正在导出 Web ZIP…' : '正在导出源码 ZIP…', 'info');
    },
    [toast],
  );

  const handleRebuild = useCallback(async () => {
    const pid = activeIdRef.current;
    if (!pid || rebuilding) return;
    setRebuilding(true);
    try {
      await api.build(pid);
      setPreviewNonce(Date.now());
      setRefreshKey((key) => key + 1);
      toast('已重新构建工程', 'success');
      await refreshProjectRef.current(pid, { silent: true });
    } catch (err) {
      toast(`重构失败：${errorMessage(err)}`, 'error');
    } finally {
      setRebuilding(false);
    }
  }, [rebuilding, toast]);

  const handleRollback = useCallback(
    async (commit: string) => {
      const pid = activeIdRef.current;
      if (!pid) return;
      try {
        const res = await api.rollback(pid, commit);
        if (res?.state && activeIdRef.current === pid) {
          setProject(res.state);
          mergeProjectSummary(res.state);
        }
        setPreviewNonce(Date.now());
        setRefreshKey((key) => key + 1);
        toast('已回退并重新构建', 'success');
        await refreshProjectRef.current(pid, { silent: true });
        void loadProjectsRef.current();
      } catch (err) {
        toast(`回退失败：${errorMessage(err)}`, 'error');
        throw err;
      }
    },
    [mergeProjectSummary, toast],
  );

  /* ── Project / asset CRUD ─────────────────────────────────────────────── */
  const handleDeleteProject = useCallback(
    async (id: string) => {
      try {
        await api.deleteProject(id);
        setProjects((prev) => prev.filter((item) => item.id !== id));
        if (activeIdRef.current === id) {
          activeIdRef.current = null;
          setActiveId(null);
          writeStorage(ACTIVE_PROJECT_KEY, null);
          setProject(null);
          setLive(EMPTY_LIVE_TURN);
          setOptimistic([]);
          setTraceOverrides({});
          setStreamArmed(false);
          setSseConnected(false);
        }
        toast('项目已删除', 'success');
      } catch (err) {
        toast(`删除项目失败：${errorMessage(err)}`, 'error');
        throw err;
      }
    },
    [toast],
  );

  const handleUploadAsset = useCallback(
    async (file: File, category = 'character'): Promise<AssetItem | null> => {
      if (!/\.glb$/i.test(file.name)) {
        toast('仅支持上传 .glb 模型文件', 'error');
        return null;
      }
      try {
        const created = await api.uploadAsset(file, category);
        await loadAssets(true);
        toast(`已上传「${assetDisplayName(created)}」到我的资产`, 'success');
        return created;
      } catch (err) {
        toast(`上传失败：${errorMessage(err)}`, 'error');
        return null;
      }
    },
    [loadAssets, toast],
  );

  const handleDeleteAsset = useCallback(
    async (asset: AssetItem) => {
      try {
        await api.deleteAsset(asset.id);
        setAttachedAssets((prev) => prev.filter((item) => item.id !== asset.id));
        await loadAssets(true);
        toast(`已删除「${assetDisplayName(asset)}」`, 'success');
      } catch (err) {
        toast(`删除素材失败：${errorMessage(err)}`, 'error');
        throw err;
      }
    },
    [loadAssets, toast],
  );

  const toggleAttachedAsset = useCallback((asset: AssetItem) => {
    setAttachedAssets((prev) =>
      prev.some((item) => item.id === asset.id)
        ? prev.filter((item) => item.id !== asset.id)
        : [...prev, asset],
    );
  }, []);

  const removeAttachedAsset = useCallback((assetId: string) => {
    setAttachedAssets((prev) => prev.filter((item) => item.id !== assetId));
  }, []);

  const handleQuoteAsset = useCallback(
    (asset: AssetItem) => {
      setAttachedAssets((prev) => (prev.some((item) => item.id === asset.id) ? prev : [...prev, asset]));
      toast(`已引用 @${assetDisplayName(asset)} 到对话`, 'success');
      window.setTimeout(() => composerRef.current?.focus(), 30);
    },
    [toast],
  );

  /* ── Settings / theme ─────────────────────────────────────────────────── */
  const handleSettingsSaved = useCallback((fresh: SettingsResponse) => {
    setSettings(fresh);
  }, []);

  const handleThemeChange = useCallback((next: ThemeMode) => {
    setTheme(next);
    setSettings((prev) => (prev ? { ...prev, theme: next } : prev));
    void api.updateSettings({ theme: next }).catch(() => undefined);
  }, []);

  /* ── Workbench layout ─────────────────────────────────────────────────── */
  const handleChangeView = useCallback(
    (view: WorkbenchView) => {
      setWorkbenchView(view);
      setWorkbenchOpen(true);
    },
    [],
  );

  const handleResizeStart = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = displayWorkbenchWidth;
    setResizing(true);

    const onMove = (moveEvent: PointerEvent) => {
      const next = startWidth + (startX - moveEvent.clientX);
      const sidebarShown = sidebarOpen && !(window.innerWidth < 1220 && showWorkbench);
      setWorkbenchWidth(clampWorkbenchWidth(next, window.innerWidth, sidebarShown));
    };
    const onUp = () => {
      setResizing(false);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  };

  /* ── Derived values ───────────────────────────────────────────────────── */
  const versions = useMemo(
    () => normalizeVersions(project?.versions, project?.current_version),
    [project?.versions, project?.current_version],
  );
  const currentVersion = versions.find((entry) => entry.isCurrent) ?? versions[versions.length - 1] ?? null;
  const build = useMemo<BuildState | null>(
    () => (project && project.last_build ? buildStateFromProject(project) : null),
    [project],
  );
  const previewBase = health?.preview_base || DEFAULT_PREVIEW_BASE;
  const isRunning = Boolean(project?.running || live.running);

  const sidebarCost = useMemo<CostInfo | null>(() => {
    if (project?.cost) return project.cost;
    if (projects.length === 0) return null;
    return projects.reduce<CostInfo>(
      (acc, item) => ({
        llm_tokens: (acc.llm_tokens ?? 0) + (item.cost?.llm_tokens ?? 0),
        llm_usd_est: (acc.llm_usd_est ?? 0) + (item.cost?.llm_usd_est ?? 0),
        meshy_credits: (acc.meshy_credits ?? 0) + (item.cost?.meshy_credits ?? 0),
      }),
      { llm_tokens: 0, llm_usd_est: 0, meshy_credits: 0 },
    );
  }, [project?.cost, projects]);

  const phase = useMemo(() => {
    if (!project) return { label: '', dot: 'bg-ink-3', pulse: false };
    if (project.pending_approval) {
      return { label: '等待确认方向', dot: 'bg-warn', pulse: Boolean(project.running || live.running) };
    }
    if (project.running || live.running) {
      return { label: live.stage || 'Agent 执行中…', dot: 'bg-warn', pulse: true };
    }
    if (project.status === 'error') return { label: '最近构建出错', dot: 'bg-danger', pulse: false };
    if (project.last_build && project.last_build.ok === false) {
      return { label: '最近构建未通过', dot: 'bg-danger', pulse: false };
    }
    if (project.status === 'ready') return { label: '就绪', dot: 'bg-ok', pulse: false };
    return { label: '空闲', dot: 'bg-ink-3', pulse: false };
  }, [project, live.running, live.stage]);

  const composerProps: Omit<ComposerProps, 'variant'> = {
    draft,
    onDraftChange: setDraft,
    onSend: () => void handleSend(),
    onStop: () => void handleStop(),
    running: isRunning,
    sending,
    stopping,
    assets,
    assetsLoading,
    attachedAssets,
    onToggleAsset: toggleAttachedAsset,
    onRemoveAsset: removeAttachedAsset,
    refImage,
    onSetRefImage: setRefImage,
    modelName:
      settings?.llm_mode === 'mock' || settings?.llm_protocol === 'mock'
        ? '模拟模式 (Mock)'
        : formatModelDisplayName(settings?.llm_model) || '',
    onOpenSettings: () => setSettingsOpen(true),
    disabled: backendOnline === false && !project,
    textareaRef: composerRef,
    autoFocus: activeId !== null,
  };

  const handleCopyWorkdir = () => {
    if (!project?.workdir) return;
    void copyText(project.workdir).then((ok) => {
      if (!ok) return;
      setCopiedPath(true);
      window.setTimeout(() => setCopiedPath(false), 1500);
    });
  };

  return (
    <TooltipProvider delayDuration={350} skipDelayDuration={120}>
      <div
        className={cn(
          'flex h-screen w-screen flex-col overflow-hidden bg-canvas text-ink',
          resizing && 'cursor-col-resize select-none',
        )}
      >
        <TopBar
          sidebarOpen={sidebarVisible}
          onToggleSidebar={() => setSidebarOpen((open) => !open)}
          project={project}
          versionLabel={currentVersion?.label ?? null}
          versionShort={currentVersion?.short ?? null}
          workbenchView={workbenchView}
          workbenchOpen={showWorkbench}
          onChangeView={handleChangeView}
          onToggleWorkbench={() => {
            if (activeId === null && workbenchView !== 'assets') {
              if (!showWorkbench) handleChangeView('assets');
              else setWorkbenchOpen(false);
              return;
            }
            setWorkbenchOpen((open) => !open);
          }}
          onOpenGodot={() => void handleOpenGodot()}
          onExport={(kind) => void handleExport(kind)}
          onRebuild={() => void handleRebuild()}
          rebuilding={rebuilding}
        />

        <div className="flex min-h-0 flex-1">
          <Sidebar
            open={sidebarVisible}
            projects={projects}
            loading={projectsLoading}
            activeId={activeId}
            onSelectProject={(id) => void selectProject(id)}
            onNewProject={goNewProject}
            onDeleteProject={handleDeleteProject}
            onOpenAssets={() => handleChangeView('assets')}
            onOpenSettings={() => setSettingsOpen(true)}
            settings={settings}
            cost={sidebarCost}
            backendOnline={backendOnline}
          />

          {/* Center: Agent conversation */}
          <main className="relative flex min-w-[380px] flex-1 flex-col bg-canvas">
            <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_340px_at_50%_-140px,rgba(99,102,241,0.075),transparent_70%)]" />

            {!activeId ? (
              <NewProjectEmpty
                backendOnline={backendOnline}
                assets={assets}
                starters={starters}
                startersLoading={startersLoading}
                startersError={startersError}
                onRetryStarters={() => void loadStarters()}
                selectedStarterId={selectedStarterId}
                onSelectStarter={setSelectedStarterId}
                onLaunchStarter={(id) => void handleLaunchStarter(id)}
                launchingStarterId={launchingStarterId}
                composer={composerProps}
              />
            ) : !project ? (
              <div className="relative z-10 flex flex-1 flex-col items-center justify-center gap-3 text-ink-3">
                <Loader2 size={20} className="animate-spin text-accent-soft" />
                <span className="text-[12px]">{projectLoading ? '正在载入项目…' : '正在打开项目…'}</span>
              </div>
            ) : (
              <>
                {/* Slim project strip */}
                <div className="relative z-10 flex h-9 shrink-0 items-center justify-between gap-2 border-b border-hairline bg-panel/50 px-4">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="relative flex h-3 w-3 shrink-0 items-center justify-center">
                      {phase.pulse ? (
                        <span className={cn('absolute h-1.5 w-1.5 animate-ping rounded-full opacity-60', phase.dot)} />
                      ) : null}
                      <span className={cn('relative h-1.5 w-1.5 rounded-full', phase.dot)} />
                    </span>
                    <span className="max-w-[260px] truncate text-[11.5px] text-ink-2">{phase.label}</span>
                    {project.workdir ? (
                      <button
                        type="button"
                        onClick={handleCopyWorkdir}
                        title={project.workdir}
                        className="hidden min-w-0 items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[10.5px] text-ink-3 transition-colors hover:bg-hover hover:text-ink-2 lg:inline-flex"
                      >
                        <FolderClosed size={11} />
                        <span className="max-w-[200px] truncate">
                          …/{project.workdir.split('/').slice(-2).join('/')}
                        </span>
                        {copiedPath ? <Check size={11} className="text-ok" /> : <Copy size={11} />}
                      </button>
                    ) : null}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <div className="hidden items-center gap-2 font-mono text-[10.5px] tabular-nums text-ink-3 sm:flex">
                      <span>{formatTokens(project.cost?.llm_tokens)} tok</span>
                      <span className="text-ink-3/50">·</span>
                      <span>{formatUsd(project.cost?.llm_usd_est)}</span>
                      <span className="text-ink-3/50">·</span>
                      <span className={(project.cost?.meshy_credits ?? 0) > 0 ? 'text-warn' : undefined}>
                        {formatCredits(project.cost?.meshy_credits)}
                      </span>
                    </div>
                    <button
                      type="button"
                      aria-label="刷新项目状态"
                      title="刷新项目状态"
                      onClick={() => void refreshProject(project.id, { silent: false })}
                      className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                    >
                      <RefreshCw size={12} />
                    </button>
                  </div>
                </div>

                <ChatThread
                  project={project}
                  assets={assets}
                  live={live}
                  optimistic={optimistic}
                  traceOverrides={traceOverrides}
                  sseConnected={sseConnected}
                  onApprove={handleApprove}
                  onPreviewImage={(src, title) => setLightbox({ src, title })}
                  onQuickPrompt={(text) => void handleQuickPrompt(text)}
                  quickPromptBusy={sending || isRunning}
                />

                {project.pending_approval ? (
                  <div className="relative z-10 shrink-0 px-5 pb-3.5 pt-1.5">
                    <div className="mx-auto w-full max-w-[780px]">
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-warn/25 bg-card px-3.5 py-2.5 shadow-[0_18px_48px_-22px_rgba(0,0,0,0.8),inset_0_1px_0_rgba(255,255,255,0.035)]">
                        <div className="flex min-w-0 items-center gap-2 text-[12.5px] text-ink-2">
                          <Sparkles size={14} className="shrink-0 text-warn" />
                          <span className="min-w-0">请在上方方案卡片点击「开始搭建」或「继续调整」</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleStop()}
                          disabled={stopping}
                          className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-danger/30 bg-danger/12 px-3 text-[12.5px] font-medium text-danger transition-colors hover:bg-danger/18 disabled:opacity-50"
                        >
                          {stopping ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : (
                            <Square size={11.5} fill="currentColor" />
                          )}
                          停止
                        </button>
                      </div>
                      <div className="mt-2 flex items-center justify-center gap-1.5 px-1 text-[10.5px] text-ink-3">
                        确认方向后会解除输入框锁定，继续和 Agent 对话
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="relative z-10 shrink-0 px-5 pb-3.5 pt-1.5">
                    <div className="mx-auto w-full max-w-[780px]">
                      <Composer variant="chat" {...composerProps} autoFocus />
                    </div>
                  </div>
                )}
              </>
            )}
          </main>

          {/* Resizable workbench */}
          {showWorkbench ? (
            <>
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label="调整工作台宽度"
                onPointerDown={handleResizeStart}
                className="group relative z-20 w-[5px] shrink-0 cursor-col-resize touch-none"
              >
                <span
                  className={cn(
                    'absolute inset-y-0 left-1/2 w-px -translate-x-1/2 transition-colors',
                    resizing ? 'bg-accent/80' : 'bg-hairline group-hover:bg-accent/60',
                  )}
                />
              </div>
              <div
                style={{ width: displayWorkbenchWidth }}
                className={cn('min-h-0 shrink-0 overflow-hidden', resizing && 'pointer-events-none')}
              >
                <Workbench
                  view={workbenchView}
                  project={project}
                  build={build}
                  versions={versions}
                  previewBase={previewBase}
                  previewNonce={previewNonce}
                  liveStage={live.stage}
                  running={isRunning}
                  nativePlaying={nativePlaying}
                  rebuilding={rebuilding}
                  refreshKey={refreshKey}
                  assets={assets}
                  assetsLoading={assetsLoading}
                  onReloadPreview={handleReloadPreview}
                  onNativePlay={() => void handleNativePlay()}
                  onRollback={handleRollback}
                  onOpenGodot={() => void handleOpenGodot()}
                  onGoToView={handleChangeView}
                  onPreviewImage={(src, title) => setLightbox({ src, title })}
                  onRefreshAssets={() => loadAssets()}
                  onUploadAsset={handleUploadAsset}
                  onDeleteAsset={handleDeleteAsset}
                  onQuoteAsset={handleQuoteAsset}
                  onRebuild={() => void handleRebuild()}
                />
              </div>
            </>
          ) : null}
        </div>

        <Toasts toasts={toasts} onDismiss={dismissToast} />
        <ImageLightbox
          src={lightbox?.src ?? null}
          title={lightbox?.title}
          onClose={() => setLightbox(null)}
        />
        <SettingsModal
          open={settingsOpen}
          onOpenChange={setSettingsOpen}
          settings={settings}
          theme={theme}
          onSaved={handleSettingsSaved}
          onThemeChange={handleThemeChange}
        />
      </div>
    </TooltipProvider>
  );
}
