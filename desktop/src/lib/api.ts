import {
  STUDIO_EVENT_TYPES,
  type ApprovePayload,
  type AssetItem,
  type ChatPayload,
  type CheckResponse,
  type CreateProjectPayload,
  type DiffResponse,
  type FileContent,
  type HealthResponse,
  type ProjectState,
  type ProjectSummary,
  type SettingsPatch,
  type SettingsResponse,
  type SkillDetail,
  type SkillInfo,
  type StarterKit,
  type StudioEvent,
} from '../types';

declare global {
  interface Window {
    studio?: {
      isElectron?: boolean;
      platform?: string;
      apiBase?: string;
      openExternal?: (url: string) => Promise<void>;
    };
  }
}

function resolveApiBase(): string {
  const fromBridge = typeof window !== 'undefined' ? window.studio?.apiBase : undefined;
  const fromEnv = import.meta.env.VITE_API_BASE as string | undefined;
  return (fromBridge || fromEnv || 'http://127.0.0.1:8741').replace(/\/+$/, '');
}

export const API_BASE = resolveApiBase();
export const DEFAULT_PREVIEW_BASE = 'http://127.0.0.1:8742';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(message: string, status = 0, detail = '') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  timeoutMs?: number;
  signal?: AbortSignal;
  rawBody?: BodyInit;
  headers?: Record<string, string>;
}

function extractDetail(payload: unknown, fallback: string): string {
  if (typeof payload === 'string' && payload.trim()) return payload.trim();
  if (payload && typeof payload === 'object') {
    const obj = payload as Record<string, unknown>;
    if (typeof obj.detail === 'string') return obj.detail;
    if (Array.isArray(obj.detail)) {
      return obj.detail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item) return String((item as { msg: unknown }).msg);
          return JSON.stringify(item);
        })
        .join('; ');
    }
    if (typeof obj.message === 'string') return obj.message;
    if (typeof obj.error === 'string') return obj.error;
  }
  return fallback;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, timeoutMs = 30_000, signal, rawBody, headers = {} } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  const onAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', onAbort, { once: true });
  }

  try {
    const init: RequestInit = {
      method,
      signal: controller.signal,
      headers: { Accept: 'application/json', ...headers },
    };
    if (rawBody !== undefined) {
      init.body = rawBody;
    } else if (body !== undefined) {
      init.body = JSON.stringify(body);
      init.headers = { 'Content-Type': 'application/json', ...init.headers };
    }

    let res: Response;
    try {
      res = await fetch(`${API_BASE}${path}`, init);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new ApiError('请求超时，请稍后重试', 0, 'timeout');
      }
      throw new ApiError(`无法连接到本地服务 (${API_BASE})`, 0, 'network');
    }

    const text = await res.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = text;
      }
    }

    if (!res.ok) {
      const detail = extractDetail(payload, res.statusText || `HTTP ${res.status}`);
      throw new ApiError(detail, res.status, detail);
    }
    return payload as T;
  } finally {
    window.clearTimeout(timer);
    if (signal) signal.removeEventListener('abort', onAbort);
  }
}

/* ── URL helpers ──────────────────────────────────────────────────────────── */

export function resolveUrl(url?: string | null, base: string = API_BASE): string | undefined {
  if (!url) return undefined;
  if (/^(https?:|data:|blob:)/i.test(url)) return url;
  if (url.startsWith('//')) return `http:${url}`;
  const cleanBase = base.replace(/\/+$/, '');
  return `${cleanBase}${url.startsWith('/') ? '' : '/'}${url}`;
}

export function resolvePreviewUrl(
  url: string | null | undefined,
  previewBase: string = DEFAULT_PREVIEW_BASE,
  nonce?: number | string,
): string | undefined {
  if (!url) return undefined;
  let full: string;
  if (/^https?:\/\//i.test(url)) full = url;
  else if (url.startsWith('//')) full = `http:${url}`;
  else full = `${previewBase.replace(/\/+$/, '')}${url.startsWith('/') ? '' : '/'}${url}`;
  if (nonce === undefined) return full;
  try {
    const parsed = new URL(full);
    parsed.searchParams.set('t', String(nonce));
    return parsed.toString();
  } catch {
    return full.includes('?') ? `${full}&t=${nonce}` : `${full}?t=${nonce}`;
  }
}

export function withCacheBust(url: string | undefined, nonce: number | string): string | undefined {
  if (!url) return undefined;
  try {
    const parsed = new URL(url);
    parsed.searchParams.set('t', String(nonce));
    return parsed.toString();
  } catch {
    return url.includes('?') ? `${url}&t=${nonce}` : `${url}?t=${nonce}`;
  }
}

export function exportZipUrl(projectId: string, kind: 'source' | 'web'): string {
  return `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/export/${kind}.zip`;
}

export function projectMediaUrl(projectId: string, filename: string, nonce?: number | string): string {
  const base = `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/media/${encodeURIComponent(filename)}`;
  return nonce === undefined ? base : `${base}?t=${nonce}`;
}

function toQuery(params: Record<string, string | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, value);
  }
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

/* ── API client ───────────────────────────────────────────────────────────── */

export const api = {
  /* System & settings */
  health(): Promise<HealthResponse> {
    return request<HealthResponse>('/api/health', { timeoutMs: 2500 });
  },

  getSettings(): Promise<SettingsResponse> {
    return request<SettingsResponse>('/api/settings');
  },

  updateSettings(patch: SettingsPatch): Promise<SettingsResponse | Record<string, unknown>> {
    return request('/api/settings', { method: 'POST', body: patch });
  },

  checkEnv(): Promise<CheckResponse> {
    return request<CheckResponse>('/api/check', { method: 'POST', timeoutMs: 60_000 });
  },

  /* Skills & assets */
  listSkills(): Promise<SkillInfo[]> {
    return request<SkillInfo[]>('/api/skills');
  },

  getSkill(name: string): Promise<SkillDetail> {
    return request<SkillDetail>(`/api/skills/${encodeURIComponent(name)}`);
  },

  async listAssets(params: { q?: string; category?: string; theme?: string; source?: string } = {}): Promise<AssetItem[]> {
    const data = await request<AssetItem[] | { assets?: AssetItem[]; items?: AssetItem[] }>(
      `/api/assets${toQuery(params)}`,
    );
    if (Array.isArray(data)) return data;
    if (data && Array.isArray(data.assets)) return data.assets;
    if (data && Array.isArray(data.items)) return data.items;
    return [];
  },

  async uploadAsset(file: File, category = 'character'): Promise<AssetItem> {
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('name', file.name.replace(/\.glb$/i, ''));
    form.append('category', category);
    try {
      return await request<AssetItem>('/api/assets/upload', {
        method: 'POST',
        rawBody: form,
        timeoutMs: 120_000,
      });
    } catch (err) {
      // Backend also accepts JSON base64 payloads — fall back when multipart is rejected.
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
        const dataUrl = await fileToDataUrl(file);
        const b64 = stripDataUrl(dataUrl);
        return request<AssetItem>('/api/assets/upload', {
          method: 'POST',
          body: {
            name: file.name.replace(/\.glb$/i, ''),
            filename: file.name,
            category,
            glb_b64: b64,
          },
          timeoutMs: 120_000,
        });
      }
      throw err;
    }
  },

  deleteAsset(assetId: string): Promise<unknown> {
    return request(`/api/assets/${encodeURIComponent(assetId)}`, { method: 'DELETE' });
  },

  listStarters(): Promise<StarterKit[]> {
    return request<StarterKit[] | { starters?: StarterKit[] }>('/api/starters').then((data) => {
      if (Array.isArray(data)) return data;
      if (data && Array.isArray(data.starters)) return data.starters;
      return [];
    });
  },

  /* Projects & versions */
  async listProjects(): Promise<ProjectSummary[]> {
    const data = await request<ProjectSummary[] | { projects?: ProjectSummary[] }>('/api/projects');
    if (Array.isArray(data)) return data;
    if (data && Array.isArray(data.projects)) return data.projects;
    return [];
  },

  createProject(payload: CreateProjectPayload): Promise<ProjectState> {
    return request<ProjectState>('/api/projects', { method: 'POST', body: payload, timeoutMs: 120_000 });
  },

  getProject(id: string): Promise<ProjectState> {
    return request<ProjectState>(`/api/projects/${encodeURIComponent(id)}`);
  },

  deleteProject(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  getFiles(id: string): Promise<unknown> {
    return request<unknown>(`/api/projects/${encodeURIComponent(id)}/files`);
  },

  getFile(id: string, path: string): Promise<FileContent> {
    return request<FileContent>(
      `/api/projects/${encodeURIComponent(id)}/file${toQuery({ path })}`,
    );
  },

  getDiff(id: string, commit: string): Promise<DiffResponse> {
    return request<DiffResponse>(
      `/api/projects/${encodeURIComponent(id)}/diff${toQuery({ commit })}`,
    );
  },

  rollback(id: string, commit: string): Promise<{ commit?: string; state?: ProjectState }> {
    return request(`/api/projects/${encodeURIComponent(id)}/rollback`, {
      method: 'POST',
      body: { commit },
      timeoutMs: 120_000,
    });
  },

  build(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/build`, { method: 'POST', timeoutMs: 120_000 });
  },

  nativePlay(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/native-play`, { method: 'POST' });
  },

  openGodot(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/open-godot`, { method: 'POST' });
  },

  openFolder(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/open-folder`, { method: 'POST' });
  },

  /* Agent conversation */
  chat(id: string, payload: ChatPayload): Promise<{ run_id?: string }> {
    return request(`/api/projects/${encodeURIComponent(id)}/chat`, {
      method: 'POST',
      body: payload,
      timeoutMs: 60_000,
    });
  },

  approve(id: string, payload: ApprovePayload): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/approve`, {
      method: 'POST',
      body: payload,
      timeoutMs: 60_000,
    });
  },

  stop(id: string): Promise<unknown> {
    return request(`/api/projects/${encodeURIComponent(id)}/stop`, { method: 'POST' });
  },
};

/* ── SSE subscription with automatic reconnect ────────────────────────────── */

export interface ProjectEventHandlers {
  onEvent: (event: StudioEvent) => void;
  onOpen?: () => void;
  onDisconnected?: () => void;
}

const RECONNECT_DELAYS = [500, 1000, 2000, 3500, 5000];

/**
 * Subscribes to `/api/projects/{id}/events`.
 * Handles both default `message` events (payload carries `type`) and named events.
 * Automatically reconnects with backoff until the returned function is called.
 */
export function subscribeProjectEvents(projectId: string, handlers: ProjectEventHandlers): () => void {
  let closed = false;
  let source: EventSource | null = null;
  let retry = 0;
  let retryTimer: number | null = null;
  let lastEventId = '';
  let disconnectedAt: number | null = null;

  const handleRaw = (raw: MessageEvent) => {
    if (raw.lastEventId) lastEventId = raw.lastEventId;
    if (typeof raw.data !== 'string' || !raw.data) return;
    try {
      const parsed = JSON.parse(raw.data) as StudioEvent | null;
      if (parsed && typeof parsed === 'object' && typeof (parsed as { type?: unknown }).type === 'string') {
        handlers.onEvent(parsed);
      }
    } catch {
      // Ignore heartbeat / non-JSON frames.
    }
  };

  const scheduleReconnect = () => {
    if (closed || retryTimer !== null) return;
    const wait = RECONNECT_DELAYS[Math.min(retry, RECONNECT_DELAYS.length - 1)];
    retry += 1;
    retryTimer = window.setTimeout(() => {
      retryTimer = null;
      connect();
    }, wait);
  };

  const connect = () => {
    if (closed) return;
    // After a long gap the backend may have restarted (sequence resets), so only resume
    // from the last event id for quick reconnects.
    if (disconnectedAt !== null && Date.now() - disconnectedAt > 4000) lastEventId = '';
    const query = lastEventId ? `?last_event_id=${encodeURIComponent(lastEventId)}` : '';
    try {
      source = new EventSource(
        `${API_BASE}/api/projects/${encodeURIComponent(projectId)}/events${query}`,
      );
    } catch {
      scheduleReconnect();
      return;
    }

    source.onopen = () => {
      retry = 0;
      disconnectedAt = null;
      handlers.onOpen?.();
    };

    source.onmessage = handleRaw;
    for (const type of STUDIO_EVENT_TYPES) {
      source.addEventListener(type, handleRaw as EventListener);
    }

    source.onerror = () => {
      handlers.onDisconnected?.();
      if (disconnectedAt === null) disconnectedAt = Date.now();
      if (closed) return;
      // Close and own the reconnect loop so HTTP errors also recover.
      if (source) {
        source.onerror = null;
        source.onmessage = null;
        for (const type of STUDIO_EVENT_TYPES) source.removeEventListener(type, handleRaw as EventListener);
        source.close();
        source = null;
      }
      scheduleReconnect();
    };
  };

  connect();

  return () => {
    closed = true;
    if (retryTimer !== null) {
      window.clearTimeout(retryTimer);
      retryTimer = null;
    }
    if (source) {
      source.onerror = null;
      source.onmessage = null;
      source.close();
      source = null;
    }
  };
}

/* ── Binary / data-url helpers ────────────────────────────────────────────── */

export function fileToDataUrl(file: File | Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(new Error('读取图片失败'));
    reader.readAsDataURL(file);
  });
}

export function stripDataUrl(dataUrl: string): string {
  const idx = dataUrl.indexOf(',');
  return idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl;
}

export function downloadFile(url: string, filename?: string): void {
  const anchor = document.createElement('a');
  anchor.href = url;
  if (filename) anchor.download = filename;
  anchor.rel = 'noopener';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  window.setTimeout(() => anchor.remove(), 500);
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.detail || err.message;
  if (err instanceof Error) return err.message;
  return String(err);
}
