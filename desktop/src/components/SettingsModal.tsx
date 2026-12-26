import { useCallback, useEffect, useRef, useState, type InputHTMLAttributes, type ReactNode } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import * as Switch from '@radix-ui/react-switch';
import * as Tabs from '@radix-ui/react-tabs';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  Moon,
  RefreshCw,
  Save,
  ShieldCheck,
  Shapes,
  Sun,
  X,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import type { CheckResponse, SettingsPatch, SettingsResponse, ThemeMode } from '../types';
import { api, errorMessage } from '../lib/api';
import { formatModelDisplayName } from '../lib/format';
import { cn } from '../lib/utils';
import { btnBase, btnPrimary, btnSecondary, btnSize, inputBase } from '../lib/styles';

type SettingsTab = 'model' | 'meshy' | 'env';
type Gen3dProvider = 'hunyuan3d' | 'meshy' | 'tripo' | 'custom' | 'mock';

interface Gen3dPreset {
  id: Exclude<Gen3dProvider, 'mock'>;
  name: string;
  hint: string;
  baseUrl: string;
}

const GEN3D_PRESETS: Gen3dPreset[] = [
  {
    id: 'hunyuan3d',
    name: '腾讯混元 3D（自部署）',
    hint: '本地 / GPU · 0 积分',
    baseUrl: 'http://127.0.0.1:8081',
  },
  {
    id: 'meshy',
    name: 'Meshy v2',
    hint: '云端 3D · 按积分',
    baseUrl: 'https://api.meshy.ai/openapi/v2',
  },
  {
    id: 'tripo',
    name: 'Tripo3D',
    hint: '云端 3D · 风格化角色',
    baseUrl: 'https://api.tripo3d.ai/v2/openapi',
  },
  {
    id: 'custom',
    name: '自定义 HTTP',
    hint: 'TRELLIS / ComfyUI / 网关',
    baseUrl: 'http://127.0.0.1:8081/generate',
  },
];

function normalizeGen3dProvider(value: string | undefined): Gen3dProvider {
  const v = (value ?? '').trim().toLowerCase();
  if (v === 'hunyuan3d' || v === 'hunyuan') return 'hunyuan3d';
  if (v === 'tripo' || v === 'tripo3d') return 'tripo';
  if (v === 'custom') return 'custom';
  if (v === 'mock') return 'mock';
  return 'meshy';
}

function gen3dDefaultUrl(provider: Gen3dProvider): string {
  return GEN3D_PRESETS.find((preset) => preset.id === provider)?.baseUrl ?? '';
}

interface SettingsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  settings: SettingsResponse | null;
  theme: ThemeMode;
  onSaved: (settings: SettingsResponse) => void;
  onThemeChange: (theme: ThemeMode) => void;
}

interface Preset {
  id: string;
  name: string;
  hint: string;
  protocol: 'openai' | 'anthropic';
  baseUrl: string;
  model: string;
}

const PRESETS: Preset[] = [
  {
    id: 'deepseek',
    name: 'DeepSeek',
    hint: 'deepseek-chat',
    protocol: 'openai',
    baseUrl: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
  },
  {
    id: 'openai',
    name: 'OpenAI',
    hint: 'gpt-4o',
    protocol: 'openai',
    baseUrl: 'https://api.openai.com/v1',
    model: 'gpt-4o',
  },
  {
    id: 'claude',
    name: 'Claude',
    hint: 'claude-sonnet-4-20250514',
    protocol: 'anthropic',
    baseUrl: 'https://api.anthropic.com',
    model: 'claude-sonnet-4-20250514',
  },
];

const TABS: Array<{ id: SettingsTab; label: string; icon: LucideIcon; title: string; subtitle: string }> = [
  {
    id: 'model',
    label: '模型配置',
    icon: Cpu,
    title: '模型配置',
    subtitle: '选择 Agent 使用的大模型协议与凭据',
  },
  {
    id: 'meshy',
    label: '3D 生成服务',
    icon: Shapes,
    title: '3D 生成服务',
    subtitle: '支持自部署腾讯混元 3D、Meshy v2、Tripo3D 与自定义 HTTP 接口',
  },
  {
    id: 'env',
    label: '环境检查',
    icon: ShieldCheck,
    title: '环境检查',
    subtitle: '实时检测 Godot、Web 模板、Chromium 与沙箱是否就绪',
  },
];

function normalizeProtocol(value: string | undefined): 'openai' | 'anthropic' {
  const v = (value ?? 'openai').toLowerCase();
  return v.includes('anthropic') || v.includes('claude') ? 'anthropic' : 'openai';
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="text-[12px] font-medium text-ink-2">{label}</span>
        {hint ? <span className="text-[10.5px] text-ink-3">{hint}</span> : null}
      </div>
      {children}
    </label>
  );
}

function InputWithIcon({
  icon: Icon,
  trailing,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { icon: LucideIcon; trailing?: ReactNode }) {
  return (
    <div className="relative">
      <Icon size={13.5} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
      <input
        {...rest}
        className={cn(inputBase, 'pl-8', trailing ? 'pr-9' : undefined, 'font-mono text-[12.5px]')}
      />
      {trailing ? <div className="absolute right-1.5 top-1/2 -translate-y-1/2">{trailing}</div> : null}
    </div>
  );
}

const switchRoot =
  'relative h-5 w-9 shrink-0 rounded-full border transition-colors data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=unchecked]:border-hairline-strong data-[state=unchecked]:bg-card-2';
const switchThumb =
  'block h-3.5 w-3.5 translate-x-0.5 rounded-full bg-white shadow-[0_1px_3px_rgba(0,0,0,0.4)] transition-transform duration-150 data-[state=checked]:translate-x-[18px]';

function ToggleRow({
  label,
  description,
  checked,
  onChange,
  ariaLabel,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  ariaLabel?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-hairline bg-canvas/40 px-3 py-2.5">
      <div className="min-w-0">
        <div className="text-[12px] font-medium text-ink">{label}</div>
        {description ? <div className="mt-0.5 text-[10.5px] leading-relaxed text-ink-3">{description}</div> : null}
      </div>
      <Switch.Root
        checked={checked}
        onCheckedChange={onChange}
        aria-label={ariaLabel ?? label}
        className={switchRoot}
      >
        <Switch.Thumb className={switchThumb} />
      </Switch.Root>
    </div>
  );
}

export function SettingsModal({
  open,
  onOpenChange,
  settings,
  theme,
  onSaved,
  onThemeChange,
}: SettingsModalProps) {
  const [tab, setTab] = useState<SettingsTab>('model');
  const [serverSettings, setServerSettings] = useState<SettingsResponse | null>(settings);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [protocol, setProtocol] = useState<'openai' | 'anthropic'>('openai');
  const [protocolTouched, setProtocolTouched] = useState(false);
  const [serverProtocolRaw, setServerProtocolRaw] = useState('openai');
  const [baseUrl, setBaseUrl] = useState('');
  const [model, setModel] = useState('');
  const [llmKey, setLlmKey] = useState('');
  const [showLlmKey, setShowLlmKey] = useState(false);
  const [meshyKey, setMeshyKey] = useState('');
  const [showMeshyKey, setShowMeshyKey] = useState(false);
  const [meshyLimit, setMeshyLimit] = useState('100');
  const [gen3dProvider, setGen3dProvider] = useState<Gen3dProvider>('meshy');
  const [gen3dBaseUrl, setGen3dBaseUrl] = useState('');
  const [gen3dKey, setGen3dKey] = useState('');
  const [showGen3dKey, setShowGen3dKey] = useState(false);
  const [gen3dTexture, setGen3dTexture] = useState(true);
  const [gen3dAsync, setGen3dAsync] = useState(false);
  const [autoApprove, setAutoApprove] = useState(false);

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedFlash, setSavedFlash] = useState(false);

  const [check, setCheck] = useState<CheckResponse | null>(null);
  const [checkLoading, setCheckLoading] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);

  const settingsRef = useRef(settings);
  settingsRef.current = settings;

  const applyServer = useCallback((s: SettingsResponse) => {
    setServerSettings(s);
    setServerProtocolRaw((s.llm_protocol || 'openai').toLowerCase());
    setProtocolTouched(false);
    setProtocol(normalizeProtocol(s.llm_protocol));
    setBaseUrl(s.llm_base_url ?? '');
    setModel(s.llm_model ?? '');
    setMeshyLimit(s.meshy_limit_credits === null || s.meshy_limit_credits === undefined ? '' : String(s.meshy_limit_credits));
    const provider = normalizeGen3dProvider(s.gen3d_provider ?? (s.meshy_mode === 'mock' ? 'mock' : undefined));
    setGen3dProvider(provider);
    setGen3dBaseUrl(s.gen3d_base_url ?? gen3dDefaultUrl(provider));
    setGen3dTexture(s.gen3d_texture ?? true);
    setGen3dAsync(Boolean(s.gen3d_async_mode));
    setAutoApprove(Boolean(s.auto_approve_plan));
    setLlmKey('');
    setMeshyKey('');
    setGen3dKey('');
  }, []);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const fresh = await api.getSettings();
      applyServer(fresh);
    } catch (err) {
      if (settingsRef.current) applyServer(settingsRef.current);
      setLoadError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [applyServer]);

  useEffect(() => {
    if (!open) return;
    setSaveError(null);
    setSavedFlash(false);
    void loadSettings();
  }, [open, loadSettings]);

  const runCheck = useCallback(async () => {
    setCheckLoading(true);
    setCheckError(null);
    try {
      const res = await api.checkEnv();
      setCheck(res);
    } catch (err) {
      setCheckError(errorMessage(err));
    } finally {
      setCheckLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) void runCheck();
  }, [open, runCheck]);

  const activePreset = PRESETS.find(
    (preset) =>
      preset.protocol === protocol &&
      preset.baseUrl.replace(/\/+$/, '') === baseUrl.trim().replace(/\/+$/, '') &&
      preset.model === model.trim(),
  );

  const handleSave = async () => {
    if (saving) return;
    setSaving(true);
    setSaveError(null);
    setSavedFlash(false);
    const rawLimit = meshyLimit.trim();
    const limitNumber = Number(rawLimit);
    const patch: SettingsPatch = {
      llm_protocol: !protocolTouched && (llmIsMock || serverProtocolRaw === 'mock') ? 'mock' : protocol,
      llm_base_url: baseUrl.trim(),
      llm_model: model.trim(),
      auto_approve_plan: autoApprove,
      gen3d_provider: gen3dProvider === 'mock' ? 'mock' : gen3dProvider,
      gen3d_texture: gen3dTexture,
      gen3d_async_mode: gen3dAsync,
      meshy_limit_credits:
        rawLimit === '' ? null : Number.isFinite(limitNumber) && limitNumber >= 0 ? Math.round(limitNumber) : 0,
    };
    if (gen3dProvider !== 'meshy') patch.gen3d_base_url = gen3dBaseUrl.trim();
    if (llmKey.trim()) patch.llm_api_key = llmKey.trim();
    if (gen3dProvider === 'meshy') {
      if (meshyKey.trim()) {
        patch.meshy_api_key = meshyKey.trim();
        patch.gen3d_api_key = meshyKey.trim();
      }
    } else if (gen3dKey.trim()) {
      patch.gen3d_api_key = gen3dKey.trim();
    }

    try {
      await api.updateSettings(patch);
      let fresh: SettingsResponse | null = null;
      try {
        fresh = await api.getSettings();
      } catch {
        fresh = null;
      }
      if (fresh) {
        applyServer(fresh);
        onSaved(fresh);
      } else if (serverSettings) {
        const merged: SettingsResponse = {
          ...serverSettings,
          ...patch,
          has_llm_key: serverSettings.has_llm_key || Boolean(patch.llm_api_key),
          has_meshy_key: serverSettings.has_meshy_key || Boolean(patch.meshy_api_key || patch.gen3d_api_key),
          has_gen3d_key: serverSettings.has_gen3d_key || Boolean(patch.gen3d_api_key || patch.meshy_api_key),
        };
        delete (merged as unknown as Record<string, unknown>).llm_api_key;
        delete (merged as unknown as Record<string, unknown>).meshy_api_key;
        delete (merged as unknown as Record<string, unknown>).gen3d_api_key;
        applyServer(merged);
        onSaved(merged);
      }
      setSavedFlash(true);
      window.setTimeout(() => setSavedFlash(false), 2400);
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const activeTabMeta = TABS.find((item) => item.id === tab) ?? TABS[0];
  const llmMode = (
    check?.llm_mode ||
    serverSettings?.llm_mode ||
    (serverProtocolRaw === 'mock' ? 'mock' : serverSettings?.llm_protocol) ||
    protocol
  ).toLowerCase();
  const meshyMode = (check?.meshy_mode || serverSettings?.meshy_mode || '').toLowerCase();
  const gen3dMode = (check?.gen3d_mode || serverSettings?.gen3d_mode || '').toLowerCase();
  const llmIsMock = llmMode === 'mock';
  const meshyIsMock = meshyMode === 'mock';
  const gen3dIsMock = gen3dMode === 'mock' || gen3dProvider === 'mock' || (gen3dProvider === 'meshy' && meshyIsMock);
  const gen3dProviderLabel =
    check?.gen3d_provider_label ||
    serverSettings?.gen3d_provider_label ||
    GEN3D_PRESETS.find((preset) => preset.id === gen3dProvider)?.name ||
    (gen3dIsMock ? '模拟模式 (Mock)' : '3D 生成服务');
  const gen3dHasKey =
    gen3dProvider === 'meshy'
      ? Boolean(serverSettings?.has_meshy_key || serverSettings?.has_gen3d_key)
      : Boolean(serverSettings?.has_gen3d_key);
  const gen3dIsSelfHosted = gen3dProvider === 'hunyuan3d' || gen3dProvider === 'custom';
  const gen3dStatusBadge = gen3dIsMock
    ? { text: '模拟模式 (Mock)', cls: 'border-accent/30 bg-accent/12 text-accent-ink' }
    : gen3dIsSelfHosted
      ? { text: '自部署 · 0 积分', cls: 'border-ok/25 bg-ok/10 text-ok' }
      : gen3dHasKey
        ? { text: '已配置密钥', cls: 'border-ok/25 bg-ok/10 text-ok' }
        : { text: '未配置密钥', cls: 'border-warn/25 bg-warn/10 text-warn' };
  const gen3dKeyHint = gen3dIsMock
    ? '模拟模式无需密钥'
    : gen3dHasKey
      ? '已配置'
      : gen3dProvider === 'hunyuan3d' || gen3dProvider === 'custom'
        ? '可选'
        : '尚未配置';
  const gen3dKeyPlaceholder = gen3dIsMock
    ? '模拟模式 (Mock) · 无需填写'
    : gen3dHasKey
      ? '已配置 · 留空保持不变'
      : gen3dProvider === 'meshy'
        ? 'msy_…'
        : gen3dProvider === 'tripo'
          ? 'tsk_…'
          : gen3dProvider === 'hunyuan3d'
            ? '可选 · 仅私有网关需要'
            : '可选 · Bearer Token';
  const settingsPath =
    serverSettings?.settings_path ||
    check?.settings_path ||
    '~/.local/share/meshloom/settings.json';

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-overlay fixed inset-0 z-[100] bg-scrim backdrop-blur-[3px]" />
        <Dialog.Content
          aria-describedby={undefined}
          className="studio-dialog fixed left-1/2 top-1/2 z-[101] flex h-[min(640px,86vh)] w-[min(880px,92vw)] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-2xl border border-hairline bg-card shadow-[0_44px_130px_-30px_rgba(0,0,0,0.88)]"
        >
          <Tabs.Root
            value={tab}
            onValueChange={(value) => setTab(value as SettingsTab)}
            orientation="vertical"
            className="flex min-h-0 w-full"
          >
            {/* Left rail */}
            <Tabs.List className="flex w-[190px] shrink-0 flex-col border-r border-hairline bg-sidebar/70 p-3">
              <div className="px-2 pb-3 pt-1 text-[13px] font-semibold tracking-tight text-ink">设置</div>
              {TABS.map((item) => {
                const Icon = item.icon;
                return (
                  <Tabs.Trigger
                    key={item.id}
                    value={item.id}
                    className="flex h-8 shrink-0 items-center gap-2 rounded-lg px-2.5 text-left text-[12.5px] text-ink-2 outline-none transition-colors hover:bg-hover hover:text-ink data-[state=active]:bg-active data-[state=active]:font-medium data-[state=active]:text-ink"
                  >
                    <Icon size={14} className="text-ink-3" />
                    {item.label}
                  </Tabs.Trigger>
                );
              })}

              <div className="mt-auto rounded-xl border border-hairline bg-card/60 p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-[11.5px] text-ink-2">
                    {theme === 'light' ? <Sun size={13} className="text-warn" /> : <Moon size={13} className="text-accent-soft" />}
                    外观
                  </div>
                  <Switch.Root
                    checked={theme === 'light'}
                    onCheckedChange={(checked) => onThemeChange(checked ? 'light' : 'dark')}
                    aria-label="切换浅色模式"
                    className={switchRoot}
                  >
                    <Switch.Thumb className={switchThumb} />
                  </Switch.Root>
                </div>
                <div className="mt-1.5 text-[10.5px] text-ink-3">
                  {theme === 'light' ? '浅色模式' : '深色模式（默认）'}
                </div>
              </div>
            </Tabs.List>

            {/* Main column */}
            <div className="flex min-w-0 flex-1 flex-col">
              <div className="flex h-[54px] shrink-0 items-center justify-between gap-3 border-b border-hairline px-6">
                <div className="min-w-0">
                  <Dialog.Title className="text-[13.5px] font-semibold tracking-tight text-ink">
                    {activeTabMeta.title}
                  </Dialog.Title>
                  <div className="mt-0.5 truncate text-[11px] text-ink-3">{activeTabMeta.subtitle}</div>
                </div>
                <Dialog.Close asChild>
                  <button
                    type="button"
                    aria-label="关闭设置"
                    className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                  >
                    <X size={15} />
                  </button>
                </Dialog.Close>
              </div>

              <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
                {loading ? (
                  <div className="space-y-4">
                    {[0, 1, 2].map((i) => (
                      <div key={i} className="space-y-2">
                        <div className="skeleton h-2.5 w-20 rounded" />
                        <div className="skeleton h-9 w-full rounded-lg" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <>
                    {loadError ? (
                      <div className="mb-4 flex items-center justify-between gap-2 rounded-lg border border-warn/25 bg-warn/8 px-3 py-2 text-[11.5px] text-warn">
                        <span className="min-w-0 truncate">读取服务端设置失败：{loadError}</span>
                        <button
                          type="button"
                          onClick={() => void loadSettings()}
                          className="shrink-0 underline underline-offset-2 hover:text-ink"
                        >
                          重试
                        </button>
                      </div>
                    ) : null}

                    {/* ── Model tab ── */}
                    <Tabs.Content value="model" className="space-y-4 outline-none">
                      {/* Quick toggle surfaced at the top so it never hides below the fold */}
                      <div className="flex items-center justify-between gap-4 rounded-xl border border-accent/20 bg-accent/[0.045] px-3 py-2.5">
                        <div className="flex min-w-0 items-center gap-2.5">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-accent/25 bg-accent/10 text-accent-soft">
                            <ShieldCheck size={14} />
                          </span>
                          <div className="min-w-0">
                            <div className="text-[12.5px] font-medium text-ink">自动确认方案</div>
                            <div className="mt-0.5 text-[10.5px] leading-relaxed text-ink-3">
                              跳过方向确认卡片，Agent 直接开始搭建；3D 生成积分仍受上限保护。
                            </div>
                          </div>
                        </div>
                        <Switch.Root
                          checked={autoApprove}
                          onCheckedChange={setAutoApprove}
                          aria-label="自动确认方案"
                          className={switchRoot}
                        >
                          <Switch.Thumb className={switchThumb} />
                        </Switch.Root>
                      </div>

                      {llmIsMock ? (
                        <div className="flex items-center gap-2 rounded-lg border border-accent/25 bg-accent/8 px-3 py-2 text-[11px] leading-relaxed text-accent-ink">
                          <CheckCircle2 size={13} className="shrink-0" />
                          <span>
                            当前为 <span className="font-medium">模拟模式 (Mock)</span>：无需真实 API Key，Agent
                            使用本地模拟回复完成全流程。
                          </span>
                        </div>
                      ) : null}

                      <div>
                        <div className="mb-1.5 text-[12px] font-medium text-ink-2">快速预设</div>
                        <div className="grid grid-cols-3 gap-2">
                          {PRESETS.map((preset) => {
                            const active = activePreset?.id === preset.id;
                            return (
                              <button
                                key={preset.id}
                                type="button"
                                onClick={() => {
                                  setProtocolTouched(true);
                                  setProtocol(preset.protocol);
                                  setBaseUrl(preset.baseUrl);
                                  setModel(preset.model);
                                }}
                                className={cn(
                                  'rounded-xl border p-2.5 text-left transition-all',
                                  active
                                    ? 'border-accent/60 bg-accent/10 shadow-[0_0_0_3px_color-mix(in_oklab,var(--accent)_10%,transparent)]'
                                    : 'border-hairline bg-canvas/40 hover:border-hairline-strong hover:bg-card-2',
                                )}
                              >
                                <div className="flex items-center justify-between gap-1">
                                  <span className="text-[12.5px] font-medium text-ink">{preset.name}</span>
                                  {active ? <Check size={12} className="text-accent-soft" /> : null}
                                </div>
                                <div className="mt-0.5 truncate font-mono text-[10px] text-ink-3">{preset.hint}</div>
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      <div>
                        <div className="mb-1.5 text-[12px] font-medium text-ink-2">接口协议</div>
                        <div className="grid grid-cols-2 gap-2">
                          {(
                            [
                              { id: 'openai', title: 'OpenAI Compatible', hint: '/chat/completions · DeepSeek / OpenAI / 兼容网关' },
                              { id: 'anthropic', title: 'Anthropic', hint: '/v1/messages · Claude 系列模型' },
                            ] as const
                          ).map((option) => {
                            const active = protocol === option.id;
                            return (
                              <button
                                key={option.id}
                                type="button"
                                onClick={() => {
                                  setProtocolTouched(true);
                                  setProtocol(option.id);
                                }}
                                className={cn(
                                  'flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all',
                                  active
                                    ? 'border-accent/60 bg-accent/10'
                                    : 'border-hairline bg-canvas/40 hover:border-hairline-strong hover:bg-card-2',
                                )}
                              >
                                <span
                                  className={cn(
                                    'mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border',
                                    active ? 'border-accent bg-accent text-white' : 'border-hairline-strong text-transparent',
                                  )}
                                >
                                  <Check size={10} strokeWidth={3} />
                                </span>
                                <span className="min-w-0">
                                  <span className="block text-[12.5px] font-medium text-ink">{option.title}</span>
                                  <span className="mt-0.5 block text-[10.5px] leading-relaxed text-ink-3">{option.hint}</span>
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      <Field label="Base URL" hint={protocol === 'anthropic' ? '例如 https://api.anthropic.com' : '例如 https://api.deepseek.com/v1'}>
                        <InputWithIcon
                          icon={Link2}
                          value={baseUrl}
                          onChange={(event) => setBaseUrl(event.target.value)}
                          placeholder={protocol === 'anthropic' ? 'https://api.anthropic.com' : 'https://api.openai.com/v1'}
                          spellCheck={false}
                        />
                      </Field>

                      <Field label="模型名称" hint="用于 Agent 工具调用循环">
                        <InputWithIcon
                          icon={Cpu}
                          value={model}
                          onChange={(event) => setModel(event.target.value)}
                          placeholder={protocol === 'anthropic' ? 'claude-sonnet-4-20250514' : 'deepseek-chat'}
                          spellCheck={false}
                        />
                      </Field>

                      <Field
                        label="API Key"
                        hint={llmIsMock ? '模拟模式无需密钥' : serverSettings?.has_llm_key ? '已配置' : '尚未配置'}
                      >
                        <InputWithIcon
                          icon={KeyRound}
                          type={showLlmKey ? 'text' : 'password'}
                          value={llmKey}
                          onChange={(event) => setLlmKey(event.target.value)}
                          placeholder={
                            llmIsMock
                              ? '模拟模式 (Mock) · 无需填写'
                              : serverSettings?.has_llm_key
                                ? '已配置 · 留空保持不变'
                                : 'sk-…'
                          }
                          autoComplete="off"
                          spellCheck={false}
                          trailing={
                            <button
                              type="button"
                              aria-label={showLlmKey ? '隐藏密钥' : '显示密钥'}
                              onClick={() => setShowLlmKey((v) => !v)}
                              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                            >
                              {showLlmKey ? <EyeOff size={13} /> : <Eye size={13} />}
                            </button>
                          }
                        />
                      </Field>

                      <div className="flex items-start gap-2 rounded-lg border border-hairline bg-canvas/40 px-3 py-2 text-[10.5px] leading-relaxed text-ink-3">
                        <Lock size={12} className="mt-0.5 shrink-0" />
                        <span>
                          密钥仅保存在本机{' '}
                          <code className="break-all font-mono text-ink-2">{settingsPath}</code>
                          （0600 权限），接口不会回显已保存的密钥。
                        </span>
                      </div>
                    </Tabs.Content>

                    {/* ── 3D generation service tab ── */}
                    <Tabs.Content value="meshy" className="space-y-5 outline-none">
                      <div className="flex items-center justify-between gap-3 rounded-xl border border-hairline bg-canvas/40 p-3">
                        <div className="flex min-w-0 items-center gap-2.5">
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-hairline bg-card text-ink-2">
                            <Shapes size={15} />
                          </span>
                          <div className="min-w-0">
                            <div className="truncate text-[12.5px] font-medium text-ink">3D 生成服务</div>
                            <div className="truncate text-[10.5px] text-ink-3">
                              {gen3dProviderLabel} · 按需生成自定义主角模型
                            </div>
                          </div>
                        </div>
                        <span
                          className={cn(
                            'shrink-0 rounded-full border px-2 py-0.5 text-[10.5px] font-medium',
                            gen3dStatusBadge.cls,
                          )}
                        >
                          {gen3dStatusBadge.text}
                        </span>
                      </div>

                      {gen3dIsMock ? (
                        <div className="flex items-center gap-2 rounded-lg border border-accent/25 bg-accent/8 px-3 py-2 text-[11px] leading-relaxed text-accent-ink">
                          <CheckCircle2 size={13} className="shrink-0" />
                          <span>
                            当前为 <span className="font-medium">模拟模式 (Mock)</span>：本地模拟 3D
                            生成结果，不消耗真实云端积分。
                          </span>
                        </div>
                      ) : null}

                      <div>
                        <div className="mb-1.5 text-[12px] font-medium text-ink-2">生成服务</div>
                        <div className="grid grid-cols-2 gap-2">
                          {GEN3D_PRESETS.map((preset) => {
                            const active = gen3dProvider === preset.id;
                            return (
                              <button
                                key={preset.id}
                                type="button"
                                onClick={() => {
                                  setGen3dProvider(preset.id);
                                  setGen3dBaseUrl(preset.baseUrl);
                                }}
                                className={cn(
                                  'rounded-xl border p-2.5 text-left transition-all',
                                  active
                                    ? 'border-accent/60 bg-accent/10 shadow-[0_0_0_3px_color-mix(in_oklab,var(--accent)_10%,transparent)]'
                                    : 'border-hairline bg-canvas/40 hover:border-hairline-strong hover:bg-card-2',
                                )}
                              >
                                <div className="flex items-center justify-between gap-1">
                                  <span className="truncate text-[12.5px] font-medium text-ink">{preset.name}</span>
                                  {active ? <Check size={12} className="shrink-0 text-accent-soft" /> : null}
                                </div>
                                <div className="mt-0.5 truncate text-[10px] text-ink-3">{preset.hint}</div>
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      {gen3dProvider === 'hunyuan3d' ? (
                        <>
                          <Field label="服务地址" hint="本地 / GPU 推理服务">
                            <InputWithIcon
                              icon={Link2}
                              value={gen3dBaseUrl}
                              onChange={(event) => setGen3dBaseUrl(event.target.value)}
                              placeholder="http://127.0.0.1:8081"
                              spellCheck={false}
                            />
                          </Field>

                          <Field label="访问令牌（可选）" hint={gen3dKeyHint}>
                            <InputWithIcon
                              icon={KeyRound}
                              type={showGen3dKey ? 'text' : 'password'}
                              value={gen3dKey}
                              onChange={(event) => setGen3dKey(event.target.value)}
                              placeholder={gen3dKeyPlaceholder}
                              autoComplete="off"
                              spellCheck={false}
                              trailing={
                                <button
                                  type="button"
                                  aria-label={showGen3dKey ? '隐藏密钥' : '显示密钥'}
                                  onClick={() => setShowGen3dKey((v) => !v)}
                                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                                >
                                  {showGen3dKey ? <EyeOff size={13} /> : <Eye size={13} />}
                                </button>
                              }
                            />
                          </Field>

                          <div className="space-y-2">
                            <ToggleRow
                              label="生成 PBR 贴图"
                              description="输出带基础色 / 法线贴图的 PBR 材质"
                              checked={gen3dTexture}
                              onChange={setGen3dTexture}
                            />
                            <ToggleRow
                              label="异步队列模式 (/send + /status，不支持时自动回退 /generate)"
                              description="适合长耗时推理，避免单次请求超时"
                              checked={gen3dAsync}
                              onChange={setGen3dAsync}
                              ariaLabel="异步队列模式"
                            />
                          </div>

                          <div className="rounded-xl border border-hairline bg-canvas/40 px-3 py-2.5 font-mono text-[10.5px] leading-relaxed text-ink-3">
                            兼容官方 Hunyuan3D-2 / 2.1：python api_server.py --port 8081，本地算力不消耗云端积分。
                          </div>
                        </>
                      ) : null}

                      {gen3dProvider === 'meshy' ? (
                        <>
                          <Field label="Meshy API Key" hint={gen3dKeyHint}>
                            <InputWithIcon
                              icon={KeyRound}
                              type={showMeshyKey ? 'text' : 'password'}
                              value={meshyKey}
                              onChange={(event) => setMeshyKey(event.target.value)}
                              placeholder={gen3dKeyPlaceholder}
                              autoComplete="off"
                              spellCheck={false}
                              trailing={
                                <button
                                  type="button"
                                  aria-label={showMeshyKey ? '隐藏密钥' : '显示密钥'}
                                  onClick={() => setShowMeshyKey((v) => !v)}
                                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                                >
                                  {showMeshyKey ? <EyeOff size={13} /> : <Eye size={13} />}
                                </button>
                              }
                            />
                          </Field>

                          <Field label="单项目积分上限" hint="留空表示不限 · 超过上限时暂停生成并请求确认">
                            <div className="flex flex-wrap items-center gap-2">
                              <input
                                type="number"
                                min={0}
                                step={10}
                                value={meshyLimit}
                                placeholder="不限"
                                onChange={(event) => setMeshyLimit(event.target.value)}
                                className={cn(inputBase, 'w-[120px] font-mono')}
                              />
                              <div className="flex items-center gap-1.5">
                                {[50, 100, 200, 500].map((value) => (
                                  <button
                                    key={value}
                                    type="button"
                                    onClick={() => setMeshyLimit(String(value))}
                                    className={cn(
                                      'inline-flex h-7 items-center rounded-lg border px-2 font-mono text-[11px] transition-colors',
                                      meshyLimit.trim() !== '' && Number(meshyLimit) === value
                                        ? 'border-accent/50 bg-accent/15 text-accent-ink'
                                        : 'border-hairline bg-card text-ink-2 hover:border-hairline-strong hover:text-ink',
                                    )}
                                  >
                                    {value}
                                  </button>
                                ))}
                                <button
                                  type="button"
                                  onClick={() => setMeshyLimit('')}
                                  className={cn(
                                    'inline-flex h-7 items-center rounded-lg border px-2 text-[11px] transition-colors',
                                    meshyLimit.trim() === ''
                                      ? 'border-accent/50 bg-accent/15 text-accent-ink'
                                      : 'border-hairline bg-card text-ink-2 hover:border-hairline-strong hover:text-ink',
                                  )}
                                >
                                  不限
                                </button>
                              </div>
                            </div>
                          </Field>

                          <ToggleRow
                            label="生成 PBR 贴图"
                            description="输出带基础色 / 法线贴图的 PBR 材质"
                            checked={gen3dTexture}
                            onChange={setGen3dTexture}
                          />

                          <div className="rounded-xl border border-warn/20 bg-warn/6 p-3 text-[11px] leading-relaxed text-ink-2">
                            <div className="mb-1 flex items-center gap-1.5 font-medium text-warn">
                              <AlertTriangle size={12.5} />
                              关于积分消耗
                            </div>
                            单次 Image-to-3D 通常消耗 5–20 credits，Text-to-3D 略高。每次生成前 Agent
                            会给出预计消耗；内置 CC0 素材库（KayKit / Quaternius）完全免费，无需消耗积分。
                          </div>
                        </>
                      ) : null}

                      {gen3dProvider === 'tripo' ? (
                        <>
                          <Field label="Tripo3D API Key" hint={gen3dKeyHint}>
                            <InputWithIcon
                              icon={KeyRound}
                              type={showGen3dKey ? 'text' : 'password'}
                              value={gen3dKey}
                              onChange={(event) => setGen3dKey(event.target.value)}
                              placeholder={gen3dKeyPlaceholder}
                              autoComplete="off"
                              spellCheck={false}
                              trailing={
                                <button
                                  type="button"
                                  aria-label={showGen3dKey ? '隐藏密钥' : '显示密钥'}
                                  onClick={() => setShowGen3dKey((v) => !v)}
                                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                                >
                                  {showGen3dKey ? <EyeOff size={13} /> : <Eye size={13} />}
                                </button>
                              }
                            />
                          </Field>

                          <Field label="服务地址" hint="默认 https://api.tripo3d.ai/v2/openapi">
                            <InputWithIcon
                              icon={Link2}
                              value={gen3dBaseUrl}
                              onChange={(event) => setGen3dBaseUrl(event.target.value)}
                              placeholder="https://api.tripo3d.ai/v2/openapi"
                              spellCheck={false}
                            />
                          </Field>

                          <Field label="单项目积分上限" hint="留空表示不限 · 超过上限时暂停生成并请求确认">
                            <div className="flex flex-wrap items-center gap-2">
                              <input
                                type="number"
                                min={0}
                                step={10}
                                value={meshyLimit}
                                placeholder="不限"
                                onChange={(event) => setMeshyLimit(event.target.value)}
                                className={cn(inputBase, 'w-[120px] font-mono')}
                              />
                              <div className="flex items-center gap-1.5">
                                {[50, 100, 200, 500].map((value) => (
                                  <button
                                    key={value}
                                    type="button"
                                    onClick={() => setMeshyLimit(String(value))}
                                    className={cn(
                                      'inline-flex h-7 items-center rounded-lg border px-2 font-mono text-[11px] transition-colors',
                                      meshyLimit.trim() !== '' && Number(meshyLimit) === value
                                        ? 'border-accent/50 bg-accent/15 text-accent-ink'
                                        : 'border-hairline bg-card text-ink-2 hover:border-hairline-strong hover:text-ink',
                                    )}
                                  >
                                    {value}
                                  </button>
                                ))}
                                <button
                                  type="button"
                                  onClick={() => setMeshyLimit('')}
                                  className={cn(
                                    'inline-flex h-7 items-center rounded-lg border px-2 text-[11px] transition-colors',
                                    meshyLimit.trim() === ''
                                      ? 'border-accent/50 bg-accent/15 text-accent-ink'
                                      : 'border-hairline bg-card text-ink-2 hover:border-hairline-strong hover:text-ink',
                                  )}
                                >
                                  不限
                                </button>
                              </div>
                            </div>
                          </Field>

                          <ToggleRow
                            label="生成 PBR 贴图"
                            description="输出带基础色 / 法线贴图的 PBR 材质"
                            checked={gen3dTexture}
                            onChange={setGen3dTexture}
                          />
                        </>
                      ) : null}

                      {gen3dProvider === 'custom' ? (
                        <>
                          <Field label="接口地址" hint="例如 http://127.0.0.1:8081/generate">
                            <InputWithIcon
                              icon={Link2}
                              value={gen3dBaseUrl}
                              onChange={(event) => setGen3dBaseUrl(event.target.value)}
                              placeholder="http://127.0.0.1:8081/generate"
                              spellCheck={false}
                            />
                          </Field>

                          <Field label="Bearer 令牌（可选）" hint={gen3dKeyHint}>
                            <InputWithIcon
                              icon={KeyRound}
                              type={showGen3dKey ? 'text' : 'password'}
                              value={gen3dKey}
                              onChange={(event) => setGen3dKey(event.target.value)}
                              placeholder={gen3dKeyPlaceholder}
                              autoComplete="off"
                              spellCheck={false}
                              trailing={
                                <button
                                  type="button"
                                  aria-label={showGen3dKey ? '隐藏密钥' : '显示密钥'}
                                  onClick={() => setShowGen3dKey((v) => !v)}
                                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                                >
                                  {showGen3dKey ? <EyeOff size={13} /> : <Eye size={13} />}
                                </button>
                              }
                            />
                          </Field>

                          <ToggleRow
                            label="请求生成贴图"
                            description="向接口传递 texture: true"
                            checked={gen3dTexture}
                            onChange={setGen3dTexture}
                          />

                          <div className="rounded-xl border border-hairline bg-canvas/40 px-3 py-2.5 font-mono text-[10.5px] leading-relaxed text-ink-3">
                            POST JSON {'{image, prompt, texture, type: "glb"}'}
                            ，支持直接返回 .glb 二进制或 JSON 中的 glb_url / glb_base64。
                          </div>
                        </>
                      ) : null}

                      {gen3dProvider !== 'hunyuan3d' && gen3dProvider !== 'meshy' && gen3dProvider !== 'tripo' && gen3dProvider !== 'custom' ? (
                        <div className="rounded-xl border border-hairline bg-canvas/40 px-3 py-2.5 text-[11px] leading-relaxed text-ink-3">
                          当前服务处于模拟模式。选择上方任意一个 3D 生成服务即可切换为真实生成。
                        </div>
                      ) : null}
                    </Tabs.Content>

                    {/* ── Env tab ── */}
                    <Tabs.Content value="env" className="space-y-4 outline-none">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-[11.5px] text-ink-3">
                          {checkLoading
                            ? '正在检测本地环境…'
                            : check
                              ? '以下为本地服务实时检测结果'
                              : '点击右侧按钮重新检测'}
                        </div>
                        <button
                          type="button"
                          disabled={checkLoading}
                          onClick={() => void runCheck()}
                          className={cn(btnBase, btnSecondary, btnSize.xs)}
                        >
                          <RefreshCw size={12} className={cn(checkLoading && 'animate-spin')} />
                          重新检测
                        </button>
                      </div>

                      {checkError ? (
                        <div className="flex items-start gap-2 rounded-xl border border-danger/25 bg-danger/8 px-3 py-2.5 text-[12px] text-danger">
                          <XCircle size={14} className="mt-0.5 shrink-0" />
                          <div className="min-w-0">
                            <div className="font-medium">环境检测失败</div>
                            <div className="mt-0.5 break-words text-[11px] opacity-90">{checkError}</div>
                          </div>
                        </div>
                      ) : null}

                      {checkLoading && !check ? (
                        <div className="space-y-2">
                          {[0, 1, 2, 3, 4, 5].map((i) => (
                            <div key={i} className="flex items-center gap-3 rounded-xl border border-hairline bg-canvas/40 p-3">
                              <div className="skeleton h-5 w-5 rounded-full" />
                              <div className="flex-1 space-y-1.5">
                                <div className="skeleton h-2.5 w-28 rounded" />
                                <div className="skeleton h-2 w-48 rounded" />
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      {check
                        ? (() => {
                            const okString = (value: string | undefined) =>
                              Boolean(value && value.trim() && !/not found|missing|未找到|未安装|不可用|error|failed/i.test(value));
                            const env3dLabel = check.gen3d_provider_label || gen3dProviderLabel;
                            const env3dStatus = (check.gen3d_status ?? '').trim();
                            const env3dConfigured = check.gen3d_configured ?? check.meshy_configured;
                            const env3dValue = env3dStatus
                              ? env3dLabel
                                ? `${env3dLabel} · ${env3dStatus}`
                                : env3dStatus
                              : gen3dIsMock
                                ? `${env3dLabel} · 模拟模式 (Mock)`
                                : env3dConfigured
                                  ? env3dLabel
                                    ? `${env3dLabel} · 已配置`
                                    : '已配置'
                                  : env3dLabel
                                    ? `${env3dLabel} · 未配置（不影响使用内置 CC0 素材）`
                                    : '未配置（不影响使用内置 CC0 素材）';
                            const env3dState: 'ok' | 'warn' | 'bad' = gen3dIsMock
                              ? 'ok'
                              : check.gen3d_configured === true
                                ? 'ok'
                                : check.gen3d_configured === false
                                  ? 'warn'
                                  : env3dStatus && /已连通|已配置|就绪|可用|ok|ready|connected|self.hosted/i.test(env3dStatus)
                                    ? 'ok'
                                    : env3dConfigured
                                      ? 'ok'
                                      : 'warn';
                            const rows: Array<{
                              label: string;
                              value: string;
                              state: 'ok' | 'warn' | 'bad';
                            }> = [
                              {
                                label: 'Godot 4.4.1',
                                value: check.godot || '未检测到',
                                state: okString(check.godot) ? 'ok' : 'bad',
                              },
                              {
                                label: 'Web 导出模板',
                                value: check.template || '未检测到',
                                state: okString(check.template) ? 'ok' : 'bad',
                              },
                              {
                                label: 'Chromium（视觉自检）',
                                value: check.browser || '未检测到',
                                state: okString(check.browser) ? 'ok' : 'bad',
                              },
                              {
                                label: 'bwrap 沙箱',
                                value: check.bwrap ? '可用 · Godot 构建在沙箱内执行' : '不可用 · 构建将回退为无沙箱模式',
                                state: check.bwrap ? 'ok' : 'warn',
                              },
                              {
                                label: 'LLM 模型',
                                value: llmIsMock
                                  ? '模拟模式 (Mock) · 无需 API Key'
                                  : check.llm_configured
                                    ? `已配置${serverSettings?.llm_model ? ` · ${formatModelDisplayName(serverSettings.llm_model)}` : ''}`
                                    : '未配置 API Key，请在「模型配置」中填写',
                                state: llmIsMock || check.llm_configured ? 'ok' : 'warn',
                              },
                              {
                                label: '3D 生成服务',
                                value: env3dValue,
                                state: env3dState,
                              },
                              {
                                label: '配置文件',
                                value: check.settings_path || settingsPath,
                                state: 'ok',
                              },
                            ];
                            return (
                              <div className="space-y-2">
                                {rows.map((row) => {
                                  const tone =
                                    row.state === 'ok'
                                      ? { icon: CheckCircle2, iconCls: 'text-ok', badge: 'border-ok/25 bg-ok/10 text-ok', text: '正常' }
                                      : row.state === 'warn'
                                        ? { icon: AlertTriangle, iconCls: 'text-warn', badge: 'border-warn/25 bg-warn/10 text-warn', text: '注意' }
                                        : { icon: XCircle, iconCls: 'text-danger', badge: 'border-danger/25 bg-danger/10 text-danger', text: '异常' };
                                  const Icon = tone.icon;
                                  return (
                                    <div
                                      key={row.label}
                                      className="flex items-start gap-3 rounded-xl border border-hairline bg-canvas/40 p-3"
                                    >
                                      <Icon size={16} className={cn('mt-0.5 shrink-0', tone.iconCls)} />
                                      <div className="min-w-0 flex-1">
                                        <div className="text-[12.5px] font-medium text-ink">{row.label}</div>
                                        <div className="mt-0.5 break-all font-mono text-[10.5px] leading-relaxed text-ink-3">
                                          {row.value}
                                        </div>
                                      </div>
                                      <span
                                        className={cn(
                                          'shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium',
                                          tone.badge,
                                        )}
                                      >
                                        {tone.text}
                                      </span>
                                    </div>
                                  );
                                })}
                              </div>
                            );
                          })()
                        : null}
                    </Tabs.Content>
                  </>
                )}
              </div>

              {/* Footer */}
              {tab !== 'env' ? (
                <div className="flex h-[58px] shrink-0 items-center justify-between gap-3 border-t border-hairline bg-panel/50 px-6">
                  <div className="min-w-0 flex-1 text-[11.5px]">
                    {saveError ? (
                      <span className="text-danger">{saveError}</span>
                    ) : savedFlash ? (
                      <span className="inline-flex items-center gap-1.5 text-ok">
                        <CheckCircle2 size={13} />
                        设置已保存
                      </span>
                    ) : (
                      <span className="text-ink-3">修改后点击右侧按钮保存生效</span>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={saving || loading}
                    onClick={() => void handleSave()}
                    className={cn(btnBase, btnPrimary, btnSize.sm, 'min-w-[104px]')}
                  >
                    {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
                    保存更改
                  </button>
                </div>
              ) : null}
            </div>
          </Tabs.Root>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
