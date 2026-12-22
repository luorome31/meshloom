import { useMemo, useState, type ReactElement } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { Check, Search, X } from 'lucide-react';
import type { AssetItem } from '../../types';
import {
  assetCategoryLabel,
  assetDisplayName,
  assetThumbnail,
  matchesAssetSearch,
} from '../../lib/format';
import { cn } from '../../lib/utils';
import { AssetThumb } from '../ui/AssetThumb';

interface AssetPickerPopoverProps {
  assets: AssetItem[];
  selectedIds: string[];
  onToggle: (asset: AssetItem) => void;
  loading?: boolean;
  side?: 'top' | 'bottom';
  align?: 'start' | 'center' | 'end';
  children: ReactElement;
}

export function AssetPickerPopover({
  assets,
  selectedIds,
  onToggle,
  loading = false,
  side = 'top',
  align = 'start',
  children,
}: AssetPickerPopoverProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const list = assets.filter((asset) => matchesAssetSearch(asset, query));
    return list.slice(0, 80);
  }, [assets, query]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);

  return (
    <Popover.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setQuery('');
      }}
    >
      <Popover.Trigger asChild>{children}</Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side={side}
          align={align}
          sideOffset={8}
          collisionPadding={12}
          className="studio-popover z-[70] w-[324px] overflow-hidden rounded-xl border border-hairline bg-card shadow-[0_24px_64px_-18px_rgba(0,0,0,0.75)]"
        >
          <div className="flex items-center gap-2 border-b border-hairline px-3 py-2.5">
            <Search size={13} className="shrink-0 text-ink-3" />
            <input
              autoFocus
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索素材名称、标签或动画…"
              className="h-5 w-full bg-transparent text-[12.5px] text-ink placeholder:text-ink-3"
            />
            {query ? (
              <button
                type="button"
                aria-label="清空搜索"
                onClick={() => setQuery('')}
                className="inline-flex h-5 w-5 items-center justify-center rounded text-ink-3 hover:bg-hover hover:text-ink"
              >
                <X size={12} />
              </button>
            ) : null}
          </div>

          <div className="max-h-[286px] overflow-y-auto p-1.5">
            {loading && assets.length === 0 ? (
              <div className="space-y-1.5 p-1">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="flex items-center gap-2.5 rounded-lg p-1.5">
                    <div className="skeleton h-9 w-9 rounded-lg" />
                    <div className="flex-1 space-y-1.5">
                      <div className="skeleton h-2.5 w-24 rounded" />
                      <div className="skeleton h-2 w-16 rounded" />
                    </div>
                  </div>
                ))}
              </div>
            ) : filtered.length === 0 ? (
              <div className="px-3 py-8 text-center text-[12px] text-ink-3">
                {assets.length === 0 ? '素材库为空，可在右侧「资产库」上传 GLB' : '没有匹配的素材'}
              </div>
            ) : (
              filtered.map((asset) => {
                const selected = selectedSet.has(asset.id);
                const animCount = asset.animations?.length ?? 0;
                return (
                  <button
                    key={asset.id}
                    type="button"
                    onClick={() => onToggle(asset)}
                    className={cn(
                      'flex w-full items-center gap-2.5 rounded-lg p-1.5 text-left transition-colors',
                      selected ? 'bg-accent/12' : 'hover:bg-hover',
                    )}
                  >
                    <AssetThumb
                      src={assetThumbnail(asset)}
                      alt={assetDisplayName(asset)}
                      className="h-9 w-9 shrink-0 rounded-lg border border-hairline bg-card-2"
                      iconSize={14}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[12.5px] font-medium text-ink">
                        {assetDisplayName(asset)}
                      </div>
                      <div className="mt-0.5 truncate text-[10.5px] text-ink-3">
                        {assetCategoryLabel(asset)}
                        {animCount > 0 ? ` · ${animCount} 个动画` : ''}
                        {asset.theme ? ` · ${asset.theme}` : ''}
                      </div>
                    </div>
                    <span
                      className={cn(
                        'flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-md border transition-colors',
                        selected
                          ? 'border-accent bg-accent text-white'
                          : 'border-hairline-strong bg-transparent text-transparent',
                      )}
                    >
                      <Check size={11} strokeWidth={2.6} />
                    </span>
                  </button>
                );
              })
            )}
          </div>

          <div className="flex items-center justify-between border-t border-hairline px-3 py-2 text-[10.5px] text-ink-3">
            <span>点击勾选，可多选引用</span>
            <span className="font-mono">{selectedIds.length > 0 ? `已选 ${selectedIds.length}` : `${assets.length} 项素材`}</span>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
