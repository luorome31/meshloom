import { useEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'motion/react';
import {
  ArrowLeft,
  Box,
  Film,
  Info,
  Loader2,
  Play,
  RefreshCw,
  Ruler,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import type { AssetFilter, AssetItem } from '../../types';
import {
  assetCategoryLabel,
  assetDisplayName,
  assetModelUrl,
  assetSourceLabel,
  assetThumbnail,
  formatDimensions,
  isGeneratedAssetSource,
  isUserAsset,
  matchesAssetFilter,
  matchesAssetSearch,
  themeLabel,
} from '../../lib/format';
import { cn, truncate } from '../../lib/utils';
import { btnBase, btnPrimary, btnSecondary, btnSize } from '../../lib/styles';
import { AssetThumb } from '../ui/AssetThumb';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Tip } from '../ui/Tooltip';
import { ModelViewer3D, type ModelInfo } from './ModelViewer3D';

type UploadCategory = 'character' | 'vehicle' | 'environment' | 'prop';

interface AssetLibraryProps {
  assets: AssetItem[];
  loading: boolean;
  onRefresh: () => void | Promise<void>;
  onUpload: (file: File, category: UploadCategory) => Promise<AssetItem | null>;
  onDelete: (asset: AssetItem) => Promise<void>;
  onQuote: (asset: AssetItem) => void;
}

const FILTERS: Array<{ id: AssetFilter; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'character', label: '角色' },
  { id: 'vehicle', label: '载具' },
  { id: 'environment', label: '场景' },
  { id: 'prop', label: '道具' },
  { id: 'mine', label: '我的资产' },
];

const UPLOAD_CATEGORIES: Array<{ id: UploadCategory; label: string }> = [
  { id: 'character', label: '角色' },
  { id: 'vehicle', label: '载具' },
  { id: 'environment', label: '场景' },
  { id: 'prop', label: '道具' },
];

export function AssetLibrary({
  assets,
  loading,
  onRefresh,
  onUpload,
  onDelete,
  onQuote,
}: AssetLibraryProps) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<AssetFilter>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadCategory, setUploadCategory] = useState<UploadCategory>('character');
  const [pendingDelete, setPendingDelete] = useState<AssetItem | null>(null);
  const [activeAnim, setActiveAnim] = useState<string | null>(null);
  const [modelInfo, setModelInfo] = useState<ModelInfo | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const selected = useMemo(
    () => (selectedId ? assets.find((asset) => asset.id === selectedId) ?? null : null),
    [assets, selectedId],
  );

  useEffect(() => {
    if (selectedId && !assets.some((asset) => asset.id === selectedId)) {
      setSelectedId(null);
    }
  }, [assets, selectedId]);

  useEffect(() => {
    setActiveAnim(null);
    setModelInfo(null);
  }, [selectedId]);

  const filtered = useMemo(
    () => assets.filter((asset) => matchesAssetFilter(asset, filter) && matchesAssetSearch(asset, query)),
    [assets, filter, query],
  );

  const handleFile = async (file: File | undefined) => {
    if (!file || uploading) return;
    setUploading(true);
    try {
      const created = await onUpload(file, uploadCategory);
      if (created) {
        setFilter('all');
        setQuery('');
        setSelectedId(created.id);
      }
    } finally {
      setUploading(false);
    }
  };

  const hasActiveFilter = filter !== 'all' || query.trim().length > 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header */}
      <div className="shrink-0 space-y-2 border-b border-hairline bg-panel/60 px-2.5 py-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <div className="relative min-w-[140px] flex-1">
            <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索素材、标签或动画…"
              className="h-8 w-full rounded-lg border border-hairline bg-canvas/60 pl-8 pr-7 text-[12px] text-ink placeholder:text-ink-3 transition-colors focus:border-accent/55 focus:ring-2 focus:ring-accent/12"
            />
            {query ? (
              <button
                type="button"
                aria-label="清空搜索"
                onClick={() => setQuery('')}
                className="absolute right-1.5 top-1/2 inline-flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-ink-3 transition-colors hover:bg-hover hover:text-ink"
              >
                <X size={12} />
              </button>
            ) : null}
          </div>

          <Tip label="刷新素材库" side="bottom">
            <button
              type="button"
              aria-label="刷新素材库"
              onClick={() => void onRefresh()}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-hairline bg-card text-ink-2 transition-colors hover:border-hairline-strong hover:text-ink"
            >
              <RefreshCw size={13} className={cn(loading && 'animate-spin')} />
            </button>
          </Tip>

          <select
            aria-label="上传分类"
            title="上传素材分类"
            value={uploadCategory}
            onChange={(event) => setUploadCategory(event.target.value as UploadCategory)}
            className="h-8 shrink-0 rounded-lg border border-hairline bg-card px-1.5 text-[11px] text-ink-2 outline-none transition-colors hover:border-hairline-strong hover:text-ink focus:border-accent/55"
          >
            {UPLOAD_CATEGORIES.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>

          <input
            ref={fileRef}
            type="file"
            accept=".glb,model/gltf-binary"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              void handleFile(file);
            }}
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileRef.current?.click()}
            title={`上传为${UPLOAD_CATEGORIES.find((item) => item.id === uploadCategory)?.label ?? '角色'}`}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-accent/30 bg-accent/12 px-2.5 text-[11.5px] font-medium text-accent-ink transition-colors hover:bg-accent/20 disabled:opacity-50"
          >
            {uploading ? <Loader2 size={12.5} className="animate-spin" /> : <Upload size={12.5} />}
            {uploading ? '上传中…' : '上传 GLB'}
          </button>
        </div>

        <div className="no-scrollbar -mx-0.5 flex items-center gap-1.5 overflow-x-auto px-0.5">
          {FILTERS.map((item) => {
            const active = filter === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setFilter(item.id)}
                className={cn(
                  'inline-flex h-[26px] shrink-0 items-center rounded-full border px-2.5 text-[11.5px] font-medium transition-colors',
                  active
                    ? 'border-accent/50 bg-accent/15 text-accent-ink'
                    : 'border-hairline bg-card/60 text-ink-2 hover:border-hairline-strong hover:text-ink',
                )}
              >
                {item.label}
              </button>
            );
          })}
          <span className="ml-auto shrink-0 pl-1 font-mono text-[10px] tabular-nums text-ink-3">
            {filtered.length}/{assets.length}
          </span>
        </div>
      </div>

      {/* Detail or grid */}
      {selected ? (
        <motion.div
          key={selected.id}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
          className="flex min-h-0 flex-1 flex-col"
        >
          <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-hairline px-2.5">
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2 text-[11.5px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
            >
              <ArrowLeft size={13} />
              返回资产库
            </button>
            <div className="flex items-center gap-1.5">
              <span className="rounded-full border border-hairline bg-card px-2 py-0.5 text-[10.5px] text-ink-2">
                {assetCategoryLabel(selected)}
              </span>
              {isGeneratedAssetSource(selected.source) ? (
                <span
                  className={cn(
                    'rounded-full border px-2 py-0.5 text-[10.5px] font-medium',
                    /meshy|tripo/i.test(selected.source)
                      ? 'border-warn/25 bg-warn/10 text-warn'
                      : 'border-ok/25 bg-ok/10 text-ok',
                  )}
                >
                  {assetSourceLabel(selected.source)}
                </span>
              ) : null}
              {isUserAsset(selected) ? (
                <span className="rounded-full border border-warn/25 bg-warn/10 px-2 py-0.5 text-[10.5px] text-warn">
                  我的资产
                </span>
              ) : null}
            </div>
          </div>

          <div className="min-h-0 flex-1 space-y-3.5 overflow-y-auto p-3">
            {/* 3D viewer */}
            <div className="relative h-[270px] w-full overflow-hidden rounded-2xl border border-hairline bg-[#0b0d11] sm:h-[310px]">
              {assetModelUrl(selected) ? (
                <ModelViewer3D
                  url={assetModelUrl(selected)!}
                  source={selected.source}
                  activeAnimation={activeAnim}
                  onLoaded={(info) => setModelInfo(info)}
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-2 text-ink-3">
                  <Box size={22} />
                  <span className="text-[12px]">该素材暂无可预览的模型文件</span>
                </div>
              )}
            </div>

            {/* Title + description */}
            <div className="px-0.5">
              <div className="flex items-baseline gap-2">
                <h3 className="min-w-0 truncate text-[15px] font-semibold tracking-tight text-ink">
                  {assetDisplayName(selected)}
                </h3>
                {selected.name && selected.zh_name && selected.name !== selected.zh_name ? (
                  <span className="truncate font-mono text-[10.5px] text-ink-3">{selected.name}</span>
                ) : null}
              </div>
              {selected.description ? (
                <p className="mt-1.5 text-[12px] leading-relaxed text-ink-2">{selected.description}</p>
              ) : null}
            </div>

            {/* Facts */}
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-xl border border-hairline bg-card/60 p-2.5">
                <div className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">
                  <Ruler size={10.5} />
                  模型尺寸
                </div>
                <div className="mt-1 font-mono text-[11.5px] text-ink">
                  {modelInfo
                    ? `${modelInfo.dimensions.x.toFixed(2)} × ${modelInfo.dimensions.y.toFixed(2)} × ${modelInfo.dimensions.z.toFixed(2)}`
                    : formatDimensions(selected.dimensions) || '—'}
                </div>
                <div className="mt-0.5 text-[10px] text-ink-3">原始单位（自动居中取景）</div>
              </div>
              <div className="rounded-xl border border-hairline bg-card/60 p-2.5">
                <div className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">
                  <Info size={10.5} />
                  来源与许可
                </div>
                <div className="mt-1 truncate text-[11.5px] text-ink">
                  {assetSourceLabel(selected.source) || (isUserAsset(selected) ? '我的资产' : '内置素材')}
                </div>
                <div className="mt-0.5 truncate text-[10px] text-ink-3">
                  {selected.license || 'CC0 / 用户上传'}
                  {selected.theme ? ` · ${themeLabel(selected.theme)}` : ''}
                </div>
              </div>
            </div>

            {/* Animations */}
            {(() => {
              const anims = modelInfo?.animations?.length ? modelInfo.animations : selected.animations ?? [];
              if (anims.length === 0) return null;
              return (
                <div>
                  <div className="mb-1.5 flex items-center justify-between px-0.5">
                    <span className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-3">
                      <Film size={10.5} />
                      动画列表
                    </span>
                    <span className="text-[10px] text-ink-3">点击可在预览中播放</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {anims.map((anim) => {
                      const active = activeAnim === anim;
                      return (
                        <button
                          key={anim}
                          type="button"
                          onClick={() => setActiveAnim(active ? null : anim)}
                          className={cn(
                            'inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-mono text-[10.5px] transition-colors',
                            active
                              ? 'border-accent/55 bg-accent/15 text-accent-ink'
                              : 'border-hairline bg-card-2 text-ink-2 hover:border-hairline-strong hover:text-ink',
                          )}
                        >
                          <Play size={9.5} fill={active ? 'currentColor' : 'none'} />
                          {anim}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })()}

            {/* Tags */}
            {selected.tags && selected.tags.length > 0 ? (
              <div className="flex flex-wrap gap-1.5 px-0.5">
                {selected.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-md border border-hairline bg-card/50 px-1.5 py-0.5 text-[10px] text-ink-3"
                  >
                    #{tag}
                  </span>
                ))}
              </div>
            ) : null}
          </div>

          {/* Actions */}
          <div className="flex shrink-0 items-center gap-2 border-t border-hairline bg-panel/60 px-3 py-2.5">
            <button
              type="button"
              onClick={() => onQuote(selected)}
              className={cn(btnBase, btnPrimary, btnSize.md, 'min-w-0 flex-1')}
            >
              @引用到对话
            </button>
            {isUserAsset(selected) ? (
              <button
                type="button"
                onClick={() => setPendingDelete(selected)}
                className={cn(btnBase, 'border border-danger/25 bg-danger/10 text-danger hover:bg-danger/15', btnSize.md, 'px-3')}
              >
                <Trash2 size={13} />
                删除
              </button>
            ) : null}
          </div>
        </motion.div>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto p-2.5">
          {loading && assets.length === 0 ? (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(132px,1fr))] gap-2.5">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="overflow-hidden rounded-xl border border-hairline bg-card">
                  <div className="skeleton aspect-square w-full" />
                  <div className="space-y-1.5 px-2.5 py-2">
                    <div className="skeleton h-2.5 w-3/4 rounded" />
                    <div className="skeleton h-2 w-1/2 rounded" />
                  </div>
                </div>
              ))}
            </div>
          ) : assets.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center px-6 py-10 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-2">
                <Box size={20} />
              </span>
              <div className="mt-4 text-[13.5px] font-medium text-ink">素材库为空</div>
              <p className="mt-1.5 max-w-[280px] text-[12px] leading-relaxed text-ink-3">
                上传一个自包含的 .glb 模型到「我的资产」，或检查本地素材服务是否已加载 CC0 素材。
              </p>
              <div className="mt-4 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  className={cn(btnBase, btnSecondary, btnSize.sm)}
                >
                  <Upload size={12.5} />
                  上传 GLB
                </button>
                <button
                  type="button"
                  onClick={() => void onRefresh()}
                  className={cn(btnBase, btnSecondary, btnSize.sm)}
                >
                  <RefreshCw size={12.5} className={cn(loading && 'animate-spin')} />
                  刷新
                </button>
              </div>
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center px-6 py-10 text-center">
              <span className="flex h-11 w-11 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-3">
                <Search size={18} />
              </span>
              <div className="mt-3.5 text-[13px] font-medium text-ink">没有匹配的素材</div>
              <p className="mt-1 max-w-[260px] text-[11.5px] leading-relaxed text-ink-3">
                {query.trim() ? `没有找到与「${truncate(query.trim(), 24)}」相关的模型。` : '当前分类下暂时没有素材。'}
              </p>
              {hasActiveFilter ? (
                <button
                  type="button"
                  onClick={() => {
                    setFilter('all');
                    setQuery('');
                  }}
                  className={cn(btnBase, btnSecondary, btnSize.sm, 'mt-4')}
                >
                  清除筛选
                </button>
              ) : null}
            </div>
          ) : (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(132px,1fr))] gap-2.5">
              {filtered.map((asset) => {
                const animCount = asset.animations?.length ?? 0;
                const mine = isUserAsset(asset);
                return (
                  <div key={asset.id} className="group relative">
                    <button
                      type="button"
                      onClick={() => setSelectedId(asset.id)}
                      className="block w-full overflow-hidden rounded-xl border border-hairline bg-card text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-hairline-strong hover:shadow-[0_16px_34px_-24px_rgba(0,0,0,0.85)]"
                    >
                      <div className="relative aspect-square overflow-hidden border-b border-hairline bg-[radial-gradient(ellipse_78%_70%_at_50%_32%,rgba(129,140,248,0.16),transparent_65%),var(--card-2)]">
                        <AssetThumb
                          src={assetThumbnail(asset)}
                          alt={assetDisplayName(asset)}
                          iconSize={22}
                          className="h-full w-full object-cover transition-transform duration-500 ease-out group-hover:scale-[1.05]"
                        />
                        <span className="pointer-events-none absolute bottom-1.5 left-1.5 inline-flex items-center gap-1 rounded-md border border-white/10 bg-black/55 px-1.5 py-0.5 text-[9.5px] font-medium text-white/90 backdrop-blur-md">
                          {assetCategoryLabel(asset)}
                          {animCount > 0 ? <span className="text-white/60">· {animCount} 动画</span> : null}
                        </span>
                      </div>
                      <div className="px-2.5 py-2">
                        <div className="truncate text-[12px] font-medium text-ink">
                          {assetDisplayName(asset)}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1 truncate text-[10px] text-ink-3">
                          {isGeneratedAssetSource(asset.source) ? (
                            <span
                              className={cn(
                                'truncate font-medium',
                                /meshy|tripo/i.test(asset.source) ? 'text-warn' : 'text-ok',
                              )}
                            >
                              {assetSourceLabel(asset.source)}
                            </span>
                          ) : mine ? (
                            <span className="text-warn">我的资产</span>
                          ) : (
                            <span className="truncate">
                              {asset.theme ? themeLabel(asset.theme) : assetSourceLabel(asset.source) || '内置'}
                            </span>
                          )}
                        </div>
                      </div>
                    </button>

                    {mine ? (
                      <button
                        type="button"
                        aria-label={`删除 ${assetDisplayName(asset)}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          setPendingDelete(asset);
                        }}
                        className="absolute left-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md border border-white/10 bg-black/55 text-white/80 opacity-0 backdrop-blur-md transition-all hover:border-danger/40 hover:bg-danger hover:text-white focus-visible:opacity-100 group-hover:opacity-100"
                      >
                        <Trash2 size={12} />
                      </button>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(pendingDelete)}
        onOpenChange={(next) => {
          if (!next) setPendingDelete(null);
        }}
        title="删除素材"
        description={
          <>
            将从「我的资产」中移除「
            <span className="font-medium text-ink">{pendingDelete ? assetDisplayName(pendingDelete) : ''}</span>
            」的模型文件与缩略图。已引用该素材的项目不受影响。
          </>
        }
        confirmLabel="删除素材"
        danger
        onConfirm={async () => {
          if (!pendingDelete) return;
          await onDelete(pendingDelete);
          if (selectedId === pendingDelete.id) setSelectedId(null);
          setPendingDelete(null);
        }}
      />
    </div>
  );
}
