/* ────────────────────────────────────────────────────────────────────────────
 * 造境台 Studio — shared API & UI types (mirrors ARCHITECTURE.md backend contract)
 * ──────────────────────────────────────────────────────────────────────────── */

export interface HealthResponse {
  ok: boolean;
  version: string;
  preview_base: string;
}

export interface SettingsResponse {
  llm_protocol: string;
  llm_base_url: string;
  llm_model: string;
  has_llm_key: boolean;
  meshy_limit_credits: number | null;
  has_meshy_key: boolean;
  auto_approve_plan: boolean;
  theme: string;
  llm_mode?: string;
  meshy_mode?: string;
  gen3d_provider?: string;
  gen3d_base_url?: string;
  gen3d_texture?: boolean;
  gen3d_async_mode?: boolean;
  has_gen3d_key?: boolean;
  gen3d_mode?: string;
  gen3d_provider_label?: string;
  gen3d_effective_url?: string;
  settings_path?: string;
}

export interface SettingsPatch {
  llm_protocol?: string;
  llm_base_url?: string;
  llm_model?: string;
  llm_api_key?: string;
  meshy_api_key?: string;
  meshy_limit_credits?: number | null;
  auto_approve_plan?: boolean;
  theme?: string;
  gen3d_provider?: string;
  gen3d_base_url?: string;
  gen3d_api_key?: string;
  gen3d_texture?: boolean;
  gen3d_async_mode?: boolean;
}

export interface CheckResponse {
  godot: string;
  template: string;
  browser: string;
  bwrap: boolean;
  llm_configured: boolean;
  meshy_configured: boolean;
  llm_mode?: string;
  meshy_mode?: string;
  gen3d_provider?: string;
  gen3d_provider_label?: string;
  gen3d_mode?: string;
  gen3d_configured?: boolean;
  gen3d_status?: string;
  settings_path?: string;
}

export interface SkillInfo {
  name: string;
  title: string;
  category: string;
  summary: string;
}

export interface SkillDetail {
  name: string;
  title: string;
  content: string;
}

export type AssetDimensions =
  | { x?: number; y?: number; z?: number; width?: number; height?: number; depth?: number }
  | number[]
  | string
  | null
  | undefined;

export interface AssetItem {
  id: string;
  name: string;
  zh_name: string;
  category: string;
  theme: string;
  tags: string[];
  source: string;
  file_url: string;
  thumbnail_url: string;
  license: string;
  animations: string[];
  dimensions?: AssetDimensions;
  description: string;
  origin?: string;
}

export interface StarterKit {
  id: string;
  title: string;
  subtitle: string;
  theme: string;
  hero_asset_id: string;
  description: string;
  tags: string[];
}

/* ── Projects ─────────────────────────────────────────────────────────────── */

export interface CostInfo {
  llm_tokens?: number;
  llm_usd_est?: number;
  meshy_credits?: number;
}

export type RawVersion = string | Record<string, unknown>;

export interface BuildState {
  ok: boolean;
  web_ready: boolean;
  imported?: boolean;
  started?: boolean;
  preview_url?: string | null;
  screenshot_url?: string | null;
  errors: string[];
  version?: string | null;
  logs?: string[];
  durationMs?: number;
}

export type RawMessage = Record<string, unknown>;

export interface ProjectState {
  id: string;
  title: string;
  created_at?: string;
  updated_at?: string;
  status?: string;
  running?: boolean;
  pending_approval?: PitchCardData | null;
  messages?: RawMessage[];
  versions?: RawVersion[];
  current_version?: string | number | null;
  preview_url?: string | null;
  screenshot_url?: string | null;
  cost?: CostInfo | null;
  files?: unknown;
  workdir?: string;
  last_build?: Partial<BuildState> | null;
  prompt?: string;
  starter_id?: string | null;
  reference_image?: string | null;
  reference_image_url?: string | null;
}

export interface ProjectSummary {
  id: string;
  title: string;
  created_at?: string;
  updated_at?: string;
  status?: string;
  running?: boolean;
  pending_approval?: unknown;
  preview_url?: string | null;
  screenshot_url?: string | null;
  current_version?: string | number | null;
  cost?: CostInfo | null;
  versions?: RawVersion[];
  message_count?: number;
  last_message?: string;
}

export interface CreateProjectPayload {
  title?: string;
  prompt?: string;
  starter_id?: string;
  reference_image_b64?: string;
  asset_ids?: string[];
}

export interface ChatPayload {
  message: string;
  image_b64?: string;
  asset_ids?: string[];
}

export interface ApprovePayload {
  approved: boolean;
  feedback?: string;
  selected_flavor?: string;
}

export interface FileContent {
  path: string;
  content: string;
  binary?: boolean;
  size?: number;
  size_bytes?: number;
}

export interface DiffResponse {
  commit: string;
  diff: string;
}

/* ── SSE events ───────────────────────────────────────────────────────────── */

export type StudioEvent =
  | { type: 'run_start'; run_id?: string }
  | { type: 'status'; stage?: string; label?: string; message?: string }
  | { type: 'assistant_delta'; text?: string }
  | { type: 'tool_start'; id: string; name?: string; args?: unknown; label?: string }
  | {
      type: 'tool_end';
      id: string;
      name?: string;
      ok?: boolean;
      summary?: string;
      duration_ms?: number;
      data?: unknown;
    }
  | {
      type: 'pitch_card';
      title?: string;
      pitch?: string;
      hero?: unknown;
      kit?: unknown;
      flavors?: unknown;
      estimated_credits?: number;
      requires_approval?: boolean;
    }
  | {
      type: 'build_update';
      ok?: boolean;
      web_ready?: boolean;
      preview_url?: string | null;
      screenshot_url?: string | null;
      errors?: unknown;
      version?: string | number | null;
    }
  | { type: 'cost_update'; llm_tokens?: number; llm_usd_est?: number; meshy_credits?: number }
  | { type: 'run_done'; status?: string; message?: string }
  | { type: 'error'; detail?: string };

export const STUDIO_EVENT_TYPES = [
  'run_start',
  'status',
  'assistant_delta',
  'tool_start',
  'tool_end',
  'pitch_card',
  'build_update',
  'cost_update',
  'run_done',
  'error',
] as const;

/* ── Normalized UI models ─────────────────────────────────────────────────── */

export type ToolStatus = 'running' | 'ok' | 'error';

export interface UiToolStep {
  id: string;
  name: string;
  label: string;
  args?: unknown;
  status: ToolStatus;
  summary?: string;
  durationMs?: number;
  data?: unknown;
}

export interface UiAttachment {
  id: string;
  name: string;
  thumbnailUrl?: string;
  category?: string;
}

export interface PitchCardData {
  title: string;
  pitch: string;
  hero: unknown;
  kit: unknown;
  flavors: string[];
  estimated_credits: number;
  requires_approval: boolean;
  provider_3d?: string;
  provider_3d_label?: string;
  resolved?: 'approved' | 'feedback' | null;
}

export interface UiMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  text: string;
  imageUrl?: string;
  assets: UiAttachment[];
  tools: UiToolStep[];
  pitch?: PitchCardData | null;
  createdAt?: string;
}

export type LiveBlock =
  | { kind: 'text'; id: string; text: string }
  | { kind: 'tools'; id: string; steps: UiToolStep[] }
  | {
      kind: 'pitch';
      id: string;
      card: PitchCardData;
      resolved?: 'approved' | 'feedback' | null;
      feedback?: string;
    };

export interface LiveTurn {
  running: boolean;
  runId: string | null;
  stage: string | null;
  blocks: LiveBlock[];
  error: string | null;
  doneStatus: string | null;
  doneMessage: string | null;
  startedAt: number | null;
}

export const EMPTY_LIVE_TURN: LiveTurn = {
  running: false,
  runId: null,
  stage: null,
  blocks: [],
  error: null,
  doneStatus: null,
  doneMessage: null,
  startedAt: null,
};

export interface VersionEntry {
  commit: string;
  short: string;
  message: string;
  timestamp?: string;
  label: string;
  isCurrent: boolean;
}

export interface FileNode {
  name: string;
  path: string;
  type: 'file' | 'dir';
  children?: FileNode[];
}

export interface DiffLine {
  kind: 'add' | 'del' | 'hunk' | 'meta' | 'ctx';
  text: string;
  oldNo?: number;
  newNo?: number;
}

export type WorkbenchView = 'stage' | 'assets' | 'files' | 'logs';
export type ThemeMode = 'dark' | 'light';
export type AssetFilter = 'all' | 'character' | 'vehicle' | 'environment' | 'prop' | 'mine';

export interface ToastItem {
  id: string;
  kind: 'info' | 'success' | 'error';
  message: string;
}
