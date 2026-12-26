import {
  type AssetDimensions,
  type AssetFilter,
  type AssetItem,
  type BuildState,
  type DiffLine,
  type FileNode,
  type LiveBlock,
  type PitchCardData,
  type RawMessage,
  type RawVersion,
  type ToolStatus,
  type UiAttachment,
  type UiMessage,
  type UiToolStep,
  type VersionEntry,
} from '../types';
import { resolveUrl } from './api';
import { nid, truncate } from './utils';

/* ── Generic coercion ─────────────────────────────────────────────────────── */

export function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

export function asString(value: unknown): string | undefined {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return undefined;
}

function parseMaybeJson(value: unknown): unknown {
  if (typeof value !== 'string') return value;
  const trimmed = value.trim();
  if (!trimmed || (!trimmed.startsWith('{') && !trimmed.startsWith('['))) return value;
  try {
    return JSON.parse(trimmed);
  } catch {
    return value;
  }
}

/* ── Formatting ───────────────────────────────────────────────────────────── */

export function formatDuration(ms: number | undefined | null): string {
  if (typeof ms !== 'number' || !Number.isFinite(ms) || ms < 0) return '';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
}

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return '';
  const time = new Date(iso).getTime();
  if (!Number.isFinite(time)) return '';
  const diff = Date.now() - time;
  if (diff < 0) return '刚刚';
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  if (diff < minute) return '刚刚';
  if (diff < hour) return `${Math.floor(diff / minute)} 分钟前`;
  if (diff < day) return `${Math.floor(diff / hour)} 小时前`;
  if (diff < 7 * day) return `${Math.floor(diff / day)} 天前`;
  const d = new Date(time);
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export function formatClock(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

export function formatTokens(tokens: number | undefined | null): string {
  if (!tokens || tokens <= 0) return '0';
  if (tokens < 1000) return String(Math.round(tokens));
  if (tokens < 1_000_000) return `${(tokens / 1000).toFixed(tokens < 10_000 ? 1 : 0)}k`;
  return `${(tokens / 1_000_000).toFixed(2)}M`;
}

export function formatUsd(usd: number | undefined | null): string {
  if (!usd || usd <= 0) return '$0.00';
  if (usd < 0.01) return `$${usd.toFixed(4)}`;
  return `$${usd.toFixed(2)}`;
}

export function formatCredits(credits: number | undefined | null): string {
  return `${Math.round(credits ?? 0)} cr`;
}

export function formatDimensions(dim: AssetDimensions): string {
  if (dim === null || dim === undefined) return '';
  if (typeof dim === 'string') return dim.trim();
  if (Array.isArray(dim)) {
    const nums = dim.filter((n): n is number => typeof n === 'number' && Number.isFinite(n));
    if (nums.length === 0) return '';
    return nums.map((n) => n.toFixed(2)).join(' × ');
  }
  if (typeof dim === 'object') {
    const x = dim.x ?? dim.width;
    const y = dim.y ?? dim.height;
    const z = dim.z ?? dim.depth;
    const nums = [x, y, z].filter((n): n is number => typeof n === 'number' && Number.isFinite(n));
    if (nums.length === 0) return '';
    return nums.map((n) => n.toFixed(2)).join(' × ');
  }
  return '';
}

const THEME_LABELS: Record<string, string> = {
  party: '派对',
  city: '都市',
  dungeon: '地牢',
  arcade: '肉鸽',
  'sci-fi': '科幻',
  scifi: '科幻',
  adventure: '冒险',
  nature: '自然',
  anime: '二次元',
  meme: '热梗',
  custom: '自定义',
};

export function themeLabel(theme: string | undefined | null): string {
  const raw = (theme ?? '').trim();
  if (!raw) return '';
  const key = raw.toLowerCase();
  return THEME_LABELS[key] ?? raw;
}

/* ── Assets ───────────────────────────────────────────────────────────────── */

export function assetDisplayName(asset: Pick<AssetItem, 'zh_name' | 'name' | 'id'>): string {
  return asset.zh_name || asset.name || asset.id;
}

export function assetThumbnail(asset: AssetItem | undefined | null): string | undefined {
  if (!asset) return undefined;
  return resolveUrl(asset.thumbnail_url || undefined);
}

export function assetModelUrl(asset: AssetItem | undefined | null): string | undefined {
  if (!asset) return undefined;
  return resolveUrl(asset.file_url || undefined);
}

export function assetBucket(asset: AssetItem): Exclude<AssetFilter, 'all' | 'mine'> {
  const cat = (asset.category ?? '').trim().toLowerCase();
  if (cat === 'character' || cat === 'characters' || cat === '角色') return 'character';
  if (cat === 'vehicle' || cat === 'vehicles' || cat === '载具') return 'vehicle';
  if (cat === 'environment' || cat === 'environments' || cat === 'scene' || cat === 'scenes' || cat === '场景') {
    return 'environment';
  }
  if (cat === 'prop' || cat === 'props' || cat === '道具') return 'prop';
  const raw = `${cat} ${asset.tags?.join(' ') ?? ''}`.toLowerCase();
  if (/veh|载具|车|ship|boat|rover|tank/.test(raw)) return 'vehicle';
  if (/env|scene|场景|地图|map|nature|dungeon|arena|terrain/.test(raw)) return 'environment';
  if (/char|角色|人物|hero/.test(raw)) return 'character';
  return 'prop';
}

export function isUserAsset(asset: AssetItem): boolean {
  if (asset.origin === 'vault') return true;
  if (asset.origin === 'builtin') return false;
  const source = (asset.source ?? '').toLowerCase();
  const category = (asset.category ?? '').toLowerCase();
  const id = (asset.id ?? '').toLowerCase();
  if (['kaykit', 'quaternius', 'builtin', 'curated', 'cc0'].includes(source)) return false;
  if (
    ['user', 'vault', 'user_vault', 'upload', 'uploaded', 'meshy', 'custom', 'mine', 'local', 'hunyuan3d', 'hunyuan', 'tripo', 'tripo3d', 'self_hosted'].includes(
      source,
    )
  ) {
    return true;
  }
  if (['user', 'vault', 'custom', 'meshy', 'hunyuan3d', 'tripo'].includes(category)) return true;
  if (
    id.startsWith('user') ||
    id.startsWith('vault') ||
    id.startsWith('meshy') ||
    id.startsWith('upload') ||
    id.startsWith('hunyuan') ||
    id.startsWith('tripo')
  ) {
    return true;
  }
  return false;
}

const ASSET_SOURCE_LABELS: Record<string, string> = {
  hunyuan3d: '混元 3D',
  hunyuan: '混元 3D',
  tripo: 'Tripo3D',
  tripo3d: 'Tripo3D',
  custom: '自定义 3D',
  meshy: 'Meshy',
  builtin: '内置素材',
  curated: '内置素材',
  cc0: 'CC0 素材',
  user: '我的资产',
  vault: '我的资产',
  upload: '用户上传',
  uploaded: '用户上传',
};

export function assetSourceLabel(source: string | undefined | null): string | undefined {
  const raw = (source ?? '').trim();
  if (!raw) return undefined;
  return ASSET_SOURCE_LABELS[raw.toLowerCase()] ?? raw;
}

export function isGeneratedAssetSource(source: string | undefined | null): boolean {
  const key = (source ?? '').trim().toLowerCase();
  return ['hunyuan3d', 'hunyuan', 'tripo', 'tripo3d', 'custom', 'meshy'].includes(key);
}

export function assetCategoryLabel(asset: AssetItem): string {
  switch (assetBucket(asset)) {
    case 'character':
      return '角色';
    case 'vehicle':
      return '载具';
    case 'environment':
      return '场景';
    case 'prop':
      return '道具';
  }
}

export function matchesAssetFilter(asset: AssetItem, filter: AssetFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'mine') return isUserAsset(asset);
  return assetBucket(asset) === filter;
}

export function matchesAssetSearch(asset: AssetItem, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const haystack = [
    asset.id,
    asset.name,
    asset.zh_name,
    asset.category,
    asset.theme,
    asset.description,
    ...(asset.tags ?? []),
    ...(asset.animations ?? []),
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return q.split(/\s+/).every((part) => haystack.includes(part));
}

export function indexAssets(assets: AssetItem[]): Map<string, AssetItem> {
  const map = new Map<string, AssetItem>();
  for (const asset of assets) map.set(asset.id, asset);
  return map;
}

export function findAssetMatch(ref: unknown, assets: AssetItem[]): AssetItem | undefined {
  if (ref === null || ref === undefined) return undefined;
  if (typeof ref === 'string') {
    const s = ref.trim().toLowerCase();
    if (!s) return undefined;
    return (
      assets.find((a) => a.id.toLowerCase() === s || a.name.toLowerCase() === s || a.zh_name.toLowerCase() === s) ??
      assets.find((a) => a.id.toLowerCase().includes(s) || a.name.toLowerCase().includes(s))
    );
  }
  const rec = asRecord(ref);
  if (!rec) return undefined;
  const id = asString(rec.id) ?? asString(rec.asset_id) ?? asString(rec.hero_asset_id);
  if (id) {
    const direct = assets.find((a) => a.id === id);
    if (direct) return direct;
  }
  const thumb = asString(rec.thumbnail_url) ?? asString(rec.thumbnail) ?? asString(rec.image_url);
  const name = asString(rec.zh_name) ?? asString(rec.name) ?? asString(rec.title);
  if (name) {
    const byName = assets.find((a) => a.zh_name === name || a.name === name);
    if (byName) return byName;
  }
  if (thumb) {
    return {
      id: id ?? 'ref',
      name: name ?? '',
      zh_name: asString(rec.zh_name) ?? name ?? id ?? '素材',
      category: '',
      theme: '',
      tags: [],
      source: '',
      file_url: '',
      thumbnail_url: thumb,
      license: '',
      animations: [],
      description: '',
    };
  }
  return undefined;
}

/* ── Tool steps ───────────────────────────────────────────────────────────── */

const TOOL_LABEL_RULES: Array<[RegExp, string]> = [
  [/generate_3d_asset|generate_3d_meshy|generate_3d|generate_model/, '生成 3D 模型'],
  [/meshy|text_to_3d|image_to_3d/, 'Meshy 3D 生成'],
  [/build|godot|verify|visual_qa|screenshot/, 'Godot 构建与视觉自检'],
  [/propose_plan|plan/, '方案确认'],
  [/skill/, '加载技能'],
  [/import_model|import_asset|add_asset|copy_asset|import/, '导入模型'],
  [/write|edit|patch|create_file|delete_file|replace/, '编辑文件'],
  [/search_asset|list_asset|find_asset|query_asset|asset/, '检索资产'],
  [/project_file|read_file|list_file|list_dir|glob|files/, '读取文件'],
];

export function toolLabel(name?: string, fallback?: string): string {
  const key = (name ?? '').toLowerCase();
  if (key) {
    for (const [pattern, label] of TOOL_LABEL_RULES) {
      if (pattern.test(key)) return label;
    }
  }
  if (fallback && fallback.trim()) return fallback.trim();
  return name || '执行工具';
}

export function toolHint(args: unknown): string | undefined {
  if (typeof args === 'string') return truncate(args, 44);
  const rec = asRecord(args);
  if (!rec) return undefined;
  for (const key of [
    'skill',
    'skill_name',
    'name',
    'path',
    'file',
    'filename',
    'query',
    'q',
    'prompt',
    'title',
    'asset_name',
    'asset_id',
    'model_id',
    'url',
  ]) {
    const value = rec[key];
    if (typeof value === 'string' && value.trim()) {
      let text = value.trim();
      if ((key === 'path' || key === 'file' || key === 'filename') && text.includes('/')) {
        text = text.split('/').filter(Boolean).pop() ?? text;
      }
      return truncate(text, 42);
    }
  }
  if (Array.isArray(rec.paths) && rec.paths.length > 0) return truncate(String(rec.paths[0]), 42);
  return undefined;
}

export function stepFromToolStart(ev: { id?: string; name?: string; args?: unknown; label?: string }): UiToolStep {
  return {
    id: ev.id || nid('tool'),
    name: ev.name || 'tool',
    label: toolLabel(ev.name, ev.label),
    args: ev.args,
    status: 'running',
  };
}

export function applyToolEndToSteps(
  steps: UiToolStep[],
  ev: { id?: string; name?: string; ok?: boolean; summary?: string; duration_ms?: number; data?: unknown },
): UiToolStep[] {
  const status: ToolStatus = ev.ok === false ? 'error' : 'ok';
  const id = ev.id || '';
  let matched = false;
  const next = steps.map((step) => {
    if (id && step.id === id) {
      matched = true;
      return {
        ...step,
        name: step.name || ev.name || 'tool',
        status,
        summary: ev.summary ?? step.summary,
        durationMs: typeof ev.duration_ms === 'number' ? ev.duration_ms : step.durationMs,
        data: ev.data !== undefined ? ev.data : step.data,
      };
    }
    return step;
  });
  if (!matched) {
    next.push({
      id: id || nid('tool'),
      name: ev.name || 'tool',
      label: toolLabel(ev.name),
      status,
      summary: ev.summary,
      durationMs: ev.duration_ms,
      data: ev.data,
    });
  }
  return next;
}

function normalizeToolRecord(raw: unknown, index: number): UiToolStep | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const name = asString(rec.name) ?? asString(rec.tool) ?? asString(rec.tool_name) ?? 'tool';
  const id = asString(rec.id) ?? asString(rec.tool_call_id) ?? `tool_${index}`;
  const args = parseMaybeJson(rec.args ?? rec.arguments ?? rec.input ?? rec.params);
  let status: ToolStatus = 'ok';
  if (rec.ok === false || rec.error || rec.status === 'error' || rec.status === 'failed') status = 'error';
  else if (rec.status === 'running' || rec.status === 'started' || rec.status === 'pending') status = 'running';
  const summaryRaw = rec.summary ?? rec.result_summary ?? rec.output ?? rec.result;
  const summary = typeof summaryRaw === 'string' ? summaryRaw : undefined;
  const durationMs =
    typeof rec.duration_ms === 'number'
      ? rec.duration_ms
      : typeof rec.durationMs === 'number'
        ? rec.durationMs
        : typeof rec.elapsed_ms === 'number'
          ? rec.elapsed_ms
          : undefined;
  const data = rec.data ?? (typeof rec.result === 'object' ? rec.result : undefined);
  return {
    id,
    name,
    label: toolLabel(name, asString(rec.label) ?? asString(rec.title)),
    args,
    status,
    summary,
    durationMs,
    data,
  };
}

/* ── Pitch cards ──────────────────────────────────────────────────────────── */

export function normalizeFlavors(raw: unknown): string[] {
  const list = Array.isArray(raw) ? raw : typeof raw === 'string' && raw.trim() ? [raw] : [];
  const out: string[] = [];
  for (const item of list) {
    if (typeof item === 'string' && item.trim()) out.push(item.trim());
    else {
      const rec = asRecord(item);
      if (!rec) continue;
      const label = asString(rec.label) ?? asString(rec.name) ?? asString(rec.title) ?? asString(rec.id);
      if (label) out.push(label);
    }
  }
  return out;
}

export function normalizePitchCard(raw: unknown): PitchCardData | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const creditsRaw = rec.estimated_credits ?? rec.meshy_credits ?? rec.credits ?? 0;
  const credits = typeof creditsRaw === 'number' ? creditsRaw : Number(creditsRaw) || 0;
  return {
    title: asString(rec.title) ?? '方案确认',
    pitch: asString(rec.pitch) ?? asString(rec.summary) ?? asString(rec.description) ?? '',
    hero: rec.hero ?? rec.hero_source ?? rec.hero_asset ?? null,
    kit: rec.kit ?? rec.selected_kit ?? rec.asset_kit ?? null,
    flavors: normalizeFlavors(rec.flavors ?? rec.flavor_options),
    estimated_credits: credits,
    requires_approval: rec.requires_approval !== false,
    provider_3d: asString(rec.provider_3d) ?? asString(rec.gen3d_provider),
    provider_3d_label: asString(rec.provider_3d_label) ?? asString(rec.gen3d_provider_label),
    resolved: rec.approved === true ? 'approved' : rec.approved === false ? 'feedback' : null,
  };
}

export function heroLabel(hero: unknown): string {
  if (typeof hero === 'string') return hero || '—';
  if (Array.isArray(hero)) {
    for (const item of hero) {
      const label = heroLabel(item);
      if (label && label !== '—') return label;
    }
    return '—';
  }
  const rec = asRecord(hero);
  if (!rec) return '—';
  return (
    asString(rec.zh_name) ??
    asString(rec.name) ??
    asString(rec.title) ??
    asString(rec.label) ??
    asString(rec.id) ??
    '—'
  );
}

export function kitLabel(kit: unknown): string {
  if (typeof kit === 'string') return kit || '—';
  if (Array.isArray(kit)) {
    const parts = kit
      .map((item) => kitLabel(item))
      .map((part) => part.trim())
      .filter((part) => part && part !== '—');
    return parts.length > 0 ? parts.join(' · ') : '—';
  }
  const rec = asRecord(kit);
  if (!rec) return '—';
  return (
    asString(rec.zh_name) ??
    asString(rec.title) ??
    asString(rec.name) ??
    asString(rec.label) ??
    asString(rec.id) ??
    '—'
  );
}

/* ── Messages ─────────────────────────────────────────────────────────────── */

export function messageText(raw: RawMessage): string {
  const direct = raw.content ?? raw.text ?? raw.message ?? raw.body;
  if (typeof direct === 'string') return direct;
  if (Array.isArray(direct)) {
    return direct
      .map((part) => {
        if (typeof part === 'string') return part;
        const rec = asRecord(part);
        if (!rec) return '';
        return asString(rec.text) ?? asString(rec.content) ?? '';
      })
      .filter(Boolean)
      .join('\n');
  }
  return '';
}

function normalizeImageUrl(value: unknown): string | undefined {
  if (typeof value !== 'string' || !value.trim()) return undefined;
  const v = value.trim();
  if (/^(https?:|data:|blob:)/i.test(v)) return v;
  if (v.startsWith('/')) return resolveUrl(v);
  if (/^[A-Za-z0-9+/=\s]+$/.test(v) && v.length > 80) {
    const mime = v.startsWith('/9j/') ? 'image/jpeg' : v.startsWith('iVBOR') ? 'image/png' : v.startsWith('UklGR') ? 'image/webp' : 'image/png';
    return `data:${mime};base64,${v.replace(/\s+/g, '')}`;
  }
  return undefined;
}

function normalizeMessageAssets(raw: RawMessage, assetIndex: Map<string, AssetItem>): UiAttachment[] {
  const out: UiAttachment[] = [];
  const seen = new Set<string>();
  const push = (item: UiAttachment) => {
    if (seen.has(item.id)) return;
    seen.add(item.id);
    out.push(item);
  };

  const rawAssets = raw.assets ?? raw.attached_assets ?? raw.asset_items;
  if (Array.isArray(rawAssets)) {
    for (const item of rawAssets) {
      if (typeof item === 'string') {
        const asset = assetIndex.get(item);
        push({
          id: item,
          name: asset ? assetDisplayName(asset) : item,
          thumbnailUrl: assetThumbnail(asset),
          category: asset ? assetCategoryLabel(asset) : undefined,
        });
      } else {
        const rec = asRecord(item);
        if (!rec) continue;
        const id = asString(rec.id) ?? asString(rec.asset_id) ?? nid('asset');
        const asset = assetIndex.get(id);
        push({
          id,
          name: asString(rec.zh_name) ?? asString(rec.name) ?? (asset ? assetDisplayName(asset) : id),
          thumbnailUrl: resolveUrl(asString(rec.thumbnail_url) ?? asString(rec.thumbnail)) ?? assetThumbnail(asset),
          category: asset ? assetCategoryLabel(asset) : asString(rec.category),
        });
      }
    }
  }

  const rawIds = raw.asset_ids ?? raw.assetIds;
  if (Array.isArray(rawIds)) {
    for (const idValue of rawIds) {
      if (typeof idValue !== 'string' || !idValue) continue;
      const asset = assetIndex.get(idValue);
      push({
        id: idValue,
        name: asset ? assetDisplayName(asset) : idValue,
        thumbnailUrl: assetThumbnail(asset),
        category: asset ? assetCategoryLabel(asset) : undefined,
      });
    }
  }
  return out;
}

export function normalizeMessages(rawMessages: unknown, assets: AssetItem[] = []): UiMessage[] {
  if (!Array.isArray(rawMessages)) return [];
  const assetIndex = indexAssets(assets);
  const out: UiMessage[] = [];

  rawMessages.forEach((item, index) => {
    const raw = asRecord(item);
    if (!raw) return;
    const roleRaw = (asString(raw.role) ?? asString(raw.type) ?? 'assistant').toLowerCase();
    if (roleRaw === 'tool' || roleRaw === 'tool_result') return;
    let role: UiMessage['role'] = 'assistant';
    if (roleRaw === 'user' || roleRaw === 'human') role = 'user';
    else if (roleRaw === 'system' || roleRaw === 'status') role = 'system';

    const text = messageText(raw);
    let imageValue: unknown =
      raw.image_url ?? raw.image ?? raw.reference_image_url ?? raw.reference_image ?? raw.image_b64 ?? raw.reference_image_b64;
    if (imageValue === undefined && Array.isArray(raw.images) && raw.images.length > 0) {
      const first = raw.images[0];
      if (typeof first === 'string') imageValue = first;
      else {
        const firstRec = asRecord(first);
        imageValue = asString(firstRec?.url) ?? asString(firstRec?.src) ?? asString(firstRec?.image_url);
      }
    }
    const imageUrl = normalizeImageUrl(imageValue);
    const attached = normalizeMessageAssets(raw, assetIndex);

    const toolsRaw = raw.tool_calls ?? raw.tools ?? raw.tool_trace ?? raw.trace ?? raw.steps ?? raw.tool_steps;
    const tools: UiToolStep[] = Array.isArray(toolsRaw)
      ? toolsRaw.map((t, i) => normalizeToolRecord(t, i)).filter((t): t is UiToolStep => t !== null)
      : [];

    const pitchRaw =
      raw.pitch_card ??
      (raw.kind === 'pitch_card' || raw.type === 'pitch_card' || raw.card_type === 'pitch' ? raw : undefined) ??
      (asRecord(raw.pitch) ? raw.pitch : undefined);
    const pitch = pitchRaw ? normalizePitchCard(pitchRaw) : null;

    if (!text && !imageUrl && attached.length === 0 && tools.length === 0 && !pitch) return;

    out.push({
      id: asString(raw.id) ?? `msg_${index}`,
      role,
      text,
      imageUrl,
      assets: attached,
      tools,
      pitch,
      createdAt: asString(raw.created_at) ?? asString(raw.timestamp) ?? asString(raw.time),
    });
  });

  return out;
}

/* ── Live turn helpers ────────────────────────────────────────────────────── */

export function appendLiveText(blocks: LiveBlock[], text: string): LiveBlock[] {
  if (!text) return blocks;
  const last = blocks[blocks.length - 1];
  if (last && last.kind === 'text') {
    return [...blocks.slice(0, -1), { ...last, text: last.text + text }];
  }
  return [...blocks, { kind: 'text', id: nid('blk'), text }];
}

export function appendLiveToolStart(
  blocks: LiveBlock[],
  ev: { id?: string; name?: string; args?: unknown; label?: string },
): LiveBlock[] {
  const step = stepFromToolStart(ev);
  const last = blocks[blocks.length - 1];
  if (last && last.kind === 'tools') {
    return [...blocks.slice(0, -1), { ...last, steps: [...last.steps, step] }];
  }
  return [...blocks, { kind: 'tools', id: nid('blk'), steps: [step] }];
}

export function applyLiveToolEnd(
  blocks: LiveBlock[],
  ev: { id?: string; name?: string; ok?: boolean; summary?: string; duration_ms?: number; data?: unknown },
): LiveBlock[] {
  let matched = false;
  const next = blocks.map((block) => {
    if (block.kind !== 'tools') return block;
    if (ev.id && block.steps.some((s) => s.id === ev.id)) matched = true;
    return { ...block, steps: applyToolEndToSteps(block.steps, ev) };
  });
  if (matched) return next;
  // Tool end without a matching start — append a fresh group at the end.
  const step = applyToolEndToSteps([], ev)[0];
  const last = next[next.length - 1];
  if (last && last.kind === 'tools') {
    return [...next.slice(0, -1), { ...last, steps: [...last.steps, step] }];
  }
  return [...next, { kind: 'tools', id: nid('blk'), steps: [step] }];
}

export function liveBlocksText(blocks: LiveBlock[]): string {
  return blocks
    .filter((b): b is Extract<LiveBlock, { kind: 'text' }> => b.kind === 'text')
    .map((b) => b.text)
    .join('\n');
}

/* ── Versions ─────────────────────────────────────────────────────────────── */

export function normalizeVersions(
  raw: RawVersion[] | undefined | null,
  currentVersion: string | number | null | undefined,
): VersionEntry[] {
  const list = Array.isArray(raw) ? raw : [];
  const parsed = list.map((item, index) => {
    if (typeof item === 'string') {
      return { n: index + 1, sha: item, shortSha: '', message: '', timestamp: undefined as string | undefined };
    }
    const rec = asRecord(item) ?? {};
    const sha = asString(rec.sha) ?? asString(rec.commit) ?? asString(rec.hash) ?? asString(rec.id) ?? '';
    const shortSha = asString(rec.short_sha) ?? asString(rec.short) ?? '';
    const nRaw = rec.n ?? rec.index ?? rec.number;
    const nNum = typeof nRaw === 'number' ? nRaw : Number(nRaw);
    return {
      n: Number.isFinite(nNum) && nNum > 0 ? nNum : index + 1,
      sha,
      shortSha,
      message: asString(rec.message) ?? asString(rec.subject) ?? asString(rec.title) ?? asString(rec.label) ?? '',
      timestamp: asString(rec.timestamp) ?? asString(rec.created_at) ?? asString(rec.date) ?? asString(rec.time),
    };
  });

  // Backend returns commits newest-first with chronological `n` (v1 = initial); present oldest-first.
  const ascending = [...parsed].sort((a, b) => a.n - b.n);
  const cur = currentVersion === null || currentVersion === undefined ? '' : String(currentVersion).trim();
  let currentIdx = -1;
  if (cur) {
    currentIdx = ascending.findIndex((entry) => {
      if (!entry.sha) return false;
      const short = entry.shortSha || entry.sha.slice(0, 7);
      return entry.sha === cur || short === cur || entry.sha.startsWith(cur) || (cur.length >= 4 && short.startsWith(cur));
    });
    if (currentIdx < 0) {
      const match = /^v?(\d+)$/i.exec(cur);
      if (match) {
        const n = Number(match[1]);
        const byN = ascending.findIndex((entry) => entry.n === n);
        if (byN >= 0) currentIdx = byN;
      }
    }
  }
  if (currentIdx < 0 && ascending.length > 0) currentIdx = ascending.length - 1;

  return ascending.map((entry, i) => {
    const short = entry.shortSha || (entry.sha ? entry.sha.slice(0, 7) : `v${entry.n || i + 1}`);
    return {
      commit: entry.sha,
      short,
      message: entry.message,
      timestamp: entry.timestamp,
      label: `v${entry.n || i + 1}`,
      isCurrent: i === currentIdx,
    };
  });
}

/* ── Files & diff ─────────────────────────────────────────────────────────── */

interface TempNode {
  name: string;
  path: string;
  type: 'file' | 'dir';
  children: Map<string, TempNode>;
}

function collectFilePaths(item: unknown, parent: string, out: string[]): void {
  if (typeof item === 'string') {
    const p = item.trim();
    if (p) out.push(parent ? `${parent}/${p}` : p);
    return;
  }
  const rec = asRecord(item);
  if (!rec) return;
  const children = Array.isArray(rec.children)
    ? rec.children
    : Array.isArray(rec.files)
      ? rec.files
      : Array.isArray(rec.items)
        ? rec.items
        : null;
  const name = asString(rec.name) ?? '';
  const explicitPath = asString(rec.path);
  const typeStr = (asString(rec.type) ?? asString(rec.kind) ?? '').toLowerCase();
  const isDir =
    children !== null ||
    rec.is_dir === true ||
    rec.isDir === true ||
    rec.dir === true ||
    typeStr === 'dir' ||
    typeStr === 'directory' ||
    typeStr === 'folder';
  const path = explicitPath ?? (name ? (parent ? `${parent}/${name}` : name) : parent);

  if (isDir) {
    if (children) {
      const isRootWrapper = !parent && (name === 'work' || name === 'root' || typeStr === 'root');
      const nextParent = isRootWrapper ? '' : path;
      for (const child of children) collectFilePaths(child, nextParent, out);
    }
    return;
  }
  if (path) out.push(path);
}

export function normalizeFileTree(raw: unknown): FileNode[] {
  let data: unknown = raw;
  const rootRec = asRecord(data);
  if (rootRec) {
    if (Array.isArray(rootRec.files)) data = rootRec.files;
    else if (Array.isArray(rootRec.tree)) data = rootRec.tree;
    else if (Array.isArray(rootRec.items)) data = rootRec.items;
    else if (Array.isArray(rootRec.children)) data = rootRec.children;
  }

  const paths: string[] = [];
  if (Array.isArray(data)) {
    for (const item of data) collectFilePaths(item, '', paths);
  } else if (typeof data === 'string') {
    for (const line of data.split(/\r?\n/)) if (line.trim()) paths.push(line.trim());
  }

  const roots = new Map<string, TempNode>();
  for (const rawPath of paths) {
    const parts = rawPath.replace(/\\/g, '/').split('/').filter((p) => p && p !== '.');
    if (parts.length > 1 && parts[0] === 'work') parts.shift();
    if (parts.length === 0) continue;
    let level = roots;
    let prefix = '';
    parts.forEach((part, i) => {
      const isFile = i === parts.length - 1;
      const fullPath = prefix ? `${prefix}/${part}` : part;
      let node = level.get(part);
      if (!node) {
        node = { name: part, path: fullPath, type: isFile ? 'file' : 'dir', children: new Map() };
        level.set(part, node);
      } else if (!isFile && node.type === 'file') {
        node.type = 'dir';
      }
      prefix = fullPath;
      if (!isFile) level = node.children;
    });
  }

  const finalize = (level: Map<string, TempNode>): FileNode[] => {
    const nodes: FileNode[] = [];
    for (const node of level.values()) {
      if (node.type === 'dir') {
        const children = finalize(node.children);
        if (children.length === 0) continue;
        nodes.push({ name: node.name, path: node.path, type: 'dir', children });
      } else {
        nodes.push({ name: node.name, path: node.path, type: 'file' });
      }
    }
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === 'dir' ? -1 : 1;
      return a.name.localeCompare(b.name, 'zh-CN', { numeric: true });
    });
    return nodes;
  };

  return finalize(roots);
}

export function parseDiff(diff: string): DiffLine[] {
  if (!diff) return [];
  const lines: DiffLine[] = [];
  let oldNo: number | undefined;
  let newNo: number | undefined;
  let inPatch = false;

  for (const rawLine of diff.split(/\r?\n/)) {
    if (!inPatch) {
      if (rawLine.startsWith('diff --git')) inPatch = true;
      lines.push({ kind: 'meta', text: rawLine });
      continue;
    }
    if (rawLine.startsWith('@@')) {
      const match = /^@@\s*-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s*@@/.exec(rawLine);
      if (match) {
        oldNo = Number(match[1]);
        newNo = Number(match[2]);
      }
      lines.push({ kind: 'hunk', text: rawLine });
      continue;
    }
    if (
      rawLine.startsWith('diff --git') ||
      rawLine.startsWith('index ') ||
      rawLine.startsWith('--- ') ||
      rawLine.startsWith('+++ ') ||
      rawLine.startsWith('new file') ||
      rawLine.startsWith('deleted file') ||
      rawLine.startsWith('similarity index') ||
      rawLine.startsWith('rename from') ||
      rawLine.startsWith('rename to') ||
      rawLine.startsWith('Binary files')
    ) {
      lines.push({ kind: 'meta', text: rawLine });
      continue;
    }
    if (rawLine.startsWith('+')) {
      lines.push({ kind: 'add', text: rawLine.slice(1), newNo });
      newNo = newNo !== undefined ? newNo + 1 : undefined;
      continue;
    }
    if (rawLine.startsWith('-')) {
      lines.push({ kind: 'del', text: rawLine.slice(1), oldNo });
      oldNo = oldNo !== undefined ? oldNo + 1 : undefined;
      continue;
    }
    if (rawLine.startsWith('\\')) {
      lines.push({ kind: 'meta', text: rawLine });
      continue;
    }
    lines.push({ kind: 'ctx', text: rawLine.startsWith(' ') ? rawLine.slice(1) : rawLine, oldNo, newNo });
    if (oldNo !== undefined) oldNo += 1;
    if (newNo !== undefined) newNo += 1;
  }
  return lines;
}

/* ── Build state ──────────────────────────────────────────────────────────── */

export function toStringArray(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item === null || item === undefined) return '';
        try {
          return JSON.stringify(item);
        } catch {
          return String(item);
        }
      })
      .filter((s) => s.length > 0);
  }
  if (typeof value === 'string' && value.trim()) return [value.trim()];
  return [];
}

export function normalizeBuildState(raw: unknown): BuildState | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const errors = toStringArray(rec.errors ?? rec.error);
  const logsRaw = rec.logs ?? rec.log ?? rec.stdout ?? rec.output;
  const logs = toStringArray(logsRaw);
  const ok = typeof rec.ok === 'boolean' ? rec.ok : errors.length === 0 && rec.web_ready === true;
  const webReady =
    typeof rec.web_ready === 'boolean'
      ? rec.web_ready
      : Boolean(asString(rec.preview_url) ?? asString(rec.web_ready));
  const durationRaw = rec.duration_ms ?? rec.durationMs;
  return {
    ok,
    web_ready: webReady,
    imported: typeof rec.imported === 'boolean' ? rec.imported : undefined,
    started: typeof rec.started === 'boolean' ? rec.started : undefined,
    preview_url: asString(rec.preview_url) ?? null,
    screenshot_url: asString(rec.screenshot_url) ?? null,
    errors,
    version: asString(rec.version) ?? null,
    logs,
    durationMs: typeof durationRaw === 'number' && Number.isFinite(durationRaw) ? durationRaw : undefined,
  };
}

export function buildStateFromProject(project: {
  last_build?: Partial<BuildState> | null;
  preview_url?: string | null;
  screenshot_url?: string | null;
  current_version?: string | number | null;
}): BuildState {
  const normalized = normalizeBuildState(project.last_build) ?? {
    ok: false,
    web_ready: false,
    preview_url: null,
    screenshot_url: null,
    errors: [],
    version: null,
    logs: [],
  };
  return {
    ...normalized,
    preview_url: normalized.preview_url ?? project.preview_url ?? null,
    screenshot_url: normalized.screenshot_url ?? project.screenshot_url ?? null,
    version: normalized.version ?? (project.current_version != null ? String(project.current_version) : null),
  };
}

export function extractScreenshotFromToolData(data: unknown, depth = 0): string | undefined {
  if (depth > 4 || data === null || data === undefined) return undefined;
  if (typeof data === 'string') {
    if (/^(\/|https?:\/\/).+\.(png|jpe?g|webp)(\?.*)?$/i.test(data) || /\/media\//.test(data)) {
      return resolveUrl(data);
    }
    return undefined;
  }
  if (Array.isArray(data)) {
    for (const item of data) {
      const found = extractScreenshotFromToolData(item, depth + 1);
      if (found) return found;
    }
    return undefined;
  }
  const rec = asRecord(data);
  if (!rec) return undefined;
  const directKeys = ['screenshot_url', 'screenshot', 'qa_screenshot', 'qa_screenshot_url', 'snapshot_url', 'snapshot'];
  for (const key of directKeys) {
    const value = rec[key];
    if (typeof value === 'string' && value.trim()) return resolveUrl(value.trim());
  }
  for (const [key, value] of Object.entries(rec)) {
    if (/error/i.test(key)) continue;
    if (/screenshot|visual_qa|qa|snapshot/i.test(key)) {
      const found = extractScreenshotFromToolData(value, depth + 1);
      if (found) return found;
    }
  }
  for (const key of ['result', 'data', 'output', 'details']) {
    if (rec[key] !== undefined) {
      const found = extractScreenshotFromToolData(rec[key], depth + 1);
      if (found) return found;
    }
  }
  return undefined;
}

export function stringifyPretty(value: unknown): string {
  if (value === undefined || value === null) return '';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/** Strip routing prefixes (e.g. `workbuddy-ai/deepseek-v4.1-flash`) for clean UI badges. */
export function formatModelDisplayName(model?: string | null): string {
  const raw = (model || '').trim();
  if (!raw) return '';
  const slash = raw.lastIndexOf('/');
  return slash >= 0 && slash < raw.length - 1 ? raw.slice(slash + 1) : raw;
}
