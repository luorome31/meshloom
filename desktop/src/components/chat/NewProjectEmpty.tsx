import { Check, Loader2, Play, RefreshCw, Sparkles } from 'lucide-react';
import type { AssetItem, StarterKit } from '../../types';
import { assetDisplayName, assetThumbnail, findAssetMatch, themeLabel } from '../../lib/format';
import { cn, truncate } from '../../lib/utils';
import { AssetThumb } from '../ui/AssetThumb';
import { Composer, type ComposerProps } from './Composer';
import { PromptSuggestion } from '../prompt-kit/prompt-suggestion';

const QUICK_IDEAS = [
  '做一个骑士收集金币的跳跃关卡',
  '搭建一条穿越熔岩的跑酷关卡',
  '生成一个夜晚墓地的探索场景',
] as const;

interface NewProjectEmptyProps {
  backendOnline: boolean | null;
  assets: AssetItem[];
  starters: StarterKit[];
  startersLoading: boolean;
  startersError: string | null;
  onRetryStarters: () => void;
  selectedStarterId: string | null;
  onSelectStarter: (id: string | null) => void;
  onLaunchStarter: (id: string) => void;
  launchingStarterId: string | null;
  composer: Omit<ComposerProps, 'variant' | 'canSendEmpty'>;
}

export function NewProjectEmpty({
  backendOnline,
  assets,
  starters,
  startersLoading,
  startersError,
  onRetryStarters,
  selectedStarterId,
  onSelectStarter,
  onLaunchStarter,
  launchingStarterId,
  composer,
}: NewProjectEmptyProps) {
  const selectedStarter = starters.find((starter) => starter.id === selectedStarterId) ?? null;

  const pickIdea = (idea: string) => {
    composer.onDraftChange(idea);
    const node = composer.textareaRef?.current;
    if (!node) return;
    node.focus();
    window.setTimeout(() => {
      const end = node.value.length;
      node.setSelectionRange(end, end);
    }, 0);
  };

  const statusTone =
    backendOnline === true
      ? 'bg-ok'
      : backendOnline === false
        ? 'bg-warn'
        : 'bg-ink-3';
  const statusText =
    backendOnline === true
      ? '本地 Godot 4.4.1 · Agent 工具链就绪'
      : backendOnline === false
        ? '正在连接本地服务…（自动重试中）'
        : '正在检查本地服务…';

  return (
    <div className="panel-glow relative min-h-0 flex-1 overflow-y-auto">
      <div className="dot-grid pointer-events-none absolute inset-0 opacity-[0.35] mask-fade-edges" />
      <div className="relative mx-auto flex min-h-full w-full max-w-[740px] flex-col justify-center px-6 py-10">
        {/* Status eyebrow */}
        <div className="mb-6 flex justify-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-hairline bg-card/70 px-3 py-1 text-[11px] text-ink-2 backdrop-blur-sm">
            <span className={cn('h-1.5 w-1.5 rounded-full', statusTone, backendOnline === null && 'animate-pulse-soft')} />
            {statusText}
          </div>
        </div>

        <h1 className="text-balance text-center text-[28px] font-semibold leading-tight tracking-[-0.025em] text-ink">
          把一句话，变成可玩的 3D 世界
        </h1>
        <p className="mx-auto mt-2.5 max-w-[500px] text-balance text-center text-[13px] leading-relaxed text-ink-2">
          描述你的想法，Meshloom会加载技能、检索 CC0 素材，并驱动 Godot 完成搭建、构建与视觉自检。
        </p>

        {/* Hero composer */}
        <div className="mt-7">
          <Composer variant="hero" canSendEmpty={Boolean(selectedStarter)} {...composer} />
          <div className="mt-3 flex flex-wrap items-center justify-center gap-1.5">
            {QUICK_IDEAS.map((idea) => (
              <PromptSuggestion
                key={idea}
                disabled={composer.disabled || composer.running}
                onClick={() => pickIdea(idea)}
              >
                <Sparkles size={11} className="shrink-0 text-accent-soft/90" />
                {idea}
              </PromptSuggestion>
            ))}
          </div>
        </div>

        {/* Playable starters */}
        <div className="mt-8">
          <div className="mb-2.5 flex items-center justify-between px-0.5">
            <div className="flex items-center gap-1.5 text-[12px] font-medium text-ink-2">
              <Sparkles size={13} className="text-accent-soft" />
              可玩模板
            </div>
            <span className="text-[10.5px] text-ink-3">精选内置 3D 示范 · 点击卡片立即体验，或「选作底稿」后补充想法</span>
          </div>

          {startersLoading && starters.length === 0 ? (
            <div className="grid grid-cols-3 gap-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="overflow-hidden rounded-xl border border-hairline bg-card">
                  <div className="skeleton aspect-[16/10] w-full" />
                  <div className="space-y-2 p-3">
                    <div className="skeleton h-2.5 w-20 rounded" />
                    <div className="skeleton h-2 w-28 rounded" />
                  </div>
                </div>
              ))}
            </div>
          ) : startersError && starters.length === 0 ? (
            <div className="flex items-center justify-between rounded-xl border border-dashed border-hairline bg-card/50 px-3.5 py-3 text-[12px] text-ink-3">
              <span>模板加载失败：{truncate(startersError, 60)}</span>
              <button
                type="button"
                onClick={onRetryStarters}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] text-accent-soft transition-colors hover:bg-accent/10"
              >
                <RefreshCw size={11.5} />
                重试
              </button>
            </div>
          ) : starters.length === 0 ? (
            <div className="rounded-xl border border-dashed border-hairline bg-card/40 px-3.5 py-3 text-center text-[12px] text-ink-3">
              暂无可用模板，直接描述你的想法即可开始
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {starters.map((starter) => {
                const selected = starter.id === selectedStarterId;
                const launching = launchingStarterId === starter.id;
                const busy = Boolean(launchingStarterId) || composer.sending;
                const heroAsset = findAssetMatch(starter.hero_asset_id, assets);
                const thumb = heroAsset ? assetThumbnail(heroAsset) : undefined;
                const heroName = heroAsset ? assetDisplayName(heroAsset) : starter.hero_asset_id;
                return (
                  <div
                    key={starter.id}
                    className={cn(
                      'group relative overflow-hidden rounded-xl border bg-card transition-all duration-200',
                      selected
                        ? 'border-accent/70 shadow-[0_0_0_3px_color-mix(in_oklab,var(--accent)_14%,transparent),0_16px_36px_-22px_rgba(0,0,0,0.8)]'
                        : 'border-hairline hover:-translate-y-0.5 hover:border-hairline-strong hover:bg-card-2 hover:shadow-[0_16px_36px_-24px_rgba(0,0,0,0.8)]',
                    )}
                  >
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onLaunchStarter(starter.id)}
                      className="block w-full text-left disabled:cursor-wait"
                    >
                      <div className="relative aspect-[16/10] overflow-hidden border-b border-hairline bg-[#0b0d11]">
                        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_80%_80%_at_50%_30%,rgba(129,140,248,0.2),transparent_65%)]" />
                        <AssetThumb
                          src={thumb}
                          alt={starter.title}
                          iconSize={22}
                          className="relative h-full w-full object-contain p-1.5 transition-transform duration-500 ease-out group-hover:scale-[1.04]"
                        />
                        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent" />
                        <span className="absolute left-2 top-2 rounded-full border border-white/10 bg-black/50 px-2 py-0.5 text-[10px] font-medium text-white/90 backdrop-blur-md">
                          {themeLabel(starter.theme) || '模板'}
                        </span>
                        {launching ? (
                          <span className="absolute inset-0 flex items-center justify-center gap-1.5 bg-black/60 text-[11px] font-medium text-white backdrop-blur-[1px]">
                            <Loader2 size={14} className="animate-spin" />
                            正在载入模板…
                          </span>
                        ) : (
                          <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-full border border-white/15 bg-black/60 px-2 py-0.5 text-[10px] font-medium text-white opacity-0 backdrop-blur-md transition-opacity duration-200 group-hover:opacity-100 group-focus-within:opacity-100">
                            <Play size={9.5} fill="currentColor" />
                            立即体验
                          </span>
                        )}
                        <span className="absolute bottom-2 left-2.5 max-w-[58%] truncate text-[10px] text-white/70">
                          {heroName}
                        </span>
                      </div>
                      <div className="p-3">
                        <div className="truncate text-[12.5px] font-medium text-ink">{starter.title}</div>
                        <div className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-ink-3">
                          {starter.subtitle || starter.description}
                        </div>
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => onSelectStarter(selected ? null : starter.id)}
                      aria-pressed={selected}
                      title={selected ? '取消选作底稿' : '选作底稿：在输入框补充想法后再生成'}
                      className={cn(
                        'absolute right-2 top-2 z-10 inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[10px] font-medium backdrop-blur-md transition-colors',
                        selected
                          ? 'border-accent/60 bg-accent text-white'
                          : 'border-white/15 bg-black/50 text-white/85 hover:bg-black/70 hover:text-white',
                      )}
                    >
                      {selected ? <Check size={10.5} strokeWidth={2.8} /> : null}
                      {selected ? '已选底稿' : '选作底稿'}
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          {selectedStarter ? (
            <div className="mt-2.5 flex items-center justify-center gap-1.5 text-[11px] text-accent-ink">
              <Check size={12} />
              已选作底稿「{selectedStarter.title}」，可在上方输入想法后发送，或直接点击模板卡片立即体验
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
