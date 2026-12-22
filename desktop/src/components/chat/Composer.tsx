import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type ClipboardEvent,
  type RefObject,
} from 'react';
import {
  ArrowUp,
  AtSign,
  Cpu,
  ImagePlus,
  Loader2,
  Square,
  X,
} from 'lucide-react';
import type { AssetItem } from '../../types';
import { assetDisplayName, assetThumbnail } from '../../lib/format';
import { fileToDataUrl } from '../../lib/api';
import { cn, truncate } from '../../lib/utils';
import { Tip } from '../ui/Tooltip';
import { AssetPickerPopover } from './AssetPickerPopover';

export interface ReferenceImage {
  dataUrl: string;
  name: string;
}

export interface ComposerProps {
  variant: 'hero' | 'chat';
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  running: boolean;
  sending: boolean;
  stopping?: boolean;
  assets: AssetItem[];
  assetsLoading?: boolean;
  attachedAssets: AssetItem[];
  onToggleAsset: (asset: AssetItem) => void;
  onRemoveAsset: (assetId: string) => void;
  refImage: ReferenceImage | null;
  onSetRefImage: (image: ReferenceImage | null) => void;
  modelName: string;
  onOpenSettings: () => void;
  placeholder?: string;
  disabled?: boolean;
  canSendEmpty?: boolean;
  autoFocus?: boolean;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  footerHint?: string;
}

export function Composer({
  variant,
  draft,
  onDraftChange,
  onSend,
  onStop,
  running,
  sending,
  stopping = false,
  assets,
  assetsLoading = false,
  attachedAssets,
  onToggleAsset,
  onRemoveAsset,
  refImage,
  onSetRefImage,
  modelName,
  onOpenSettings,
  placeholder,
  disabled = false,
  canSendEmpty = false,
  autoFocus = false,
  textareaRef,
  footerHint,
}: ComposerProps) {
  const localRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const dragDepth = useRef(0);

  const setTextarea = (node: HTMLTextAreaElement | null) => {
    localRef.current = node;
    if (textareaRef) textareaRef.current = node;
  };

  // Auto-grow textarea
  useEffect(() => {
    const node = localRef.current;
    if (!node) return;
    node.style.height = 'auto';
    const maxHeight = variant === 'hero' ? 168 : 148;
    node.style.height = `${Math.min(node.scrollHeight, maxHeight)}px`;
  }, [draft, variant]);

  useEffect(() => {
    if (autoFocus) {
      const node = localRef.current;
      if (node) {
        node.focus();
        const end = node.value.length;
        node.setSelectionRange(end, end);
      }
    }
  }, [autoFocus]);

  const loadImageFile = (file: File | null | undefined) => {
    if (!file || !file.type.startsWith('image/')) return;
    void fileToDataUrl(file).then((dataUrl) => {
      if (dataUrl) onSetRefImage({ dataUrl, name: file.name || '参考图.png' });
    });
  };

  const handlePaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const items = event.clipboardData?.items;
    if (!items) return;
    for (const item of Array.from(items)) {
      if (item.kind === 'file' && item.type.startsWith('image/')) {
        const file = item.getAsFile();
        if (file) {
          event.preventDefault();
          loadImageFile(file);
          return;
        }
      }
    }
  };

  const handleDragEnter = (event: DragEvent<HTMLDivElement>) => {
    if (!event.dataTransfer?.types?.includes('Files')) return;
    event.preventDefault();
    dragDepth.current += 1;
    setDragOver(true);
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    if (event.dataTransfer?.types?.includes('Files')) event.preventDefault();
  };

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setDragOver(false);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragDepth.current = 0;
    setDragOver(false);
    const files = Array.from(event.dataTransfer?.files ?? []);
    const image = files.find((file) => file.type.startsWith('image/'));
    if (image) loadImageFile(image);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      if (event.nativeEvent.isComposing) return;
      event.preventDefault();
      if (!running && !sending && !disabled) onSend();
    }
  };

  const hasContent = Boolean(draft.trim()) || attachedAssets.length > 0 || Boolean(refImage);
  const canSend = !disabled && !sending && !running && (hasContent || canSendEmpty);
  const attachedIds = attachedAssets.map((asset) => asset.id);

  return (
    <div className="w-full">
      <div
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={cn(
          'relative border bg-card transition-all duration-200',
          variant === 'hero'
            ? 'rounded-[18px] p-3 shadow-[0_24px_70px_-30px_rgba(0,0,0,0.85),inset_0_1px_0_rgba(255,255,255,0.04)]'
            : 'rounded-2xl p-2.5 shadow-[0_18px_48px_-22px_rgba(0,0,0,0.8),inset_0_1px_0_rgba(255,255,255,0.035)]',
          'border-hairline focus-within:border-accent/45 focus-within:shadow-[0_0_0_3px_color-mix(in_oklab,var(--accent)_11%,transparent),0_24px_70px_-30px_rgba(0,0,0,0.85)]',
        )}
      >
        {/* Attached chips */}
        {(attachedAssets.length > 0 || refImage) && (
          <div className="mb-2 flex flex-wrap items-center gap-1.5 px-0.5">
            {refImage ? (
              <div className="group relative flex items-center gap-2 rounded-lg border border-hairline bg-card-2 py-1 pl-1 pr-6">
                <img
                  src={refImage.dataUrl}
                  alt={refImage.name}
                  className="h-8 w-8 rounded-md border border-hairline object-cover"
                />
                <div className="max-w-[120px]">
                  <div className="truncate text-[11px] font-medium text-ink">参考图</div>
                  <div className="truncate text-[10px] text-ink-3">{refImage.name}</div>
                </div>
                <button
                  type="button"
                  aria-label="移除参考图"
                  onClick={() => onSetRefImage(null)}
                  className="absolute right-1 top-1 inline-flex h-4 w-4 items-center justify-center rounded text-ink-3 transition-colors hover:bg-hover hover:text-ink"
                >
                  <X size={11} />
                </button>
              </div>
            ) : null}

            {attachedAssets.map((asset) => (
              <div
                key={asset.id}
                className="flex items-center gap-1.5 rounded-lg border border-accent/25 bg-accent/10 py-1 pl-1 pr-1.5 text-[11.5px] text-accent-ink"
              >
                <img
                  src={assetThumbnail(asset)}
                  alt=""
                  className="h-5 w-5 rounded object-cover"
                  onError={(event) => {
                    (event.currentTarget as HTMLImageElement).style.visibility = 'hidden';
                  }}
                />
                <span className="max-w-[120px] truncate">@{truncate(assetDisplayName(asset), 14)}</span>
                <button
                  type="button"
                  aria-label={`移除 ${assetDisplayName(asset)}`}
                  onClick={() => onRemoveAsset(asset.id)}
                  className="inline-flex h-4 w-4 items-center justify-center rounded text-accent-ink/70 transition-colors hover:bg-accent/20 hover:text-ink"
                >
                  <X size={11} />
                </button>
              </div>
            ))}
          </div>
        )}

        <textarea
          ref={setTextarea}
          value={draft}
          onChange={(event) => onDraftChange(event.target.value)}
          onKeyDown={handleKeyDown}
          onPaste={handlePaste}
          rows={variant === 'hero' ? 3 : 1}
          disabled={disabled}
          placeholder={
            placeholder ??
            (variant === 'hero'
              ? '描述你想搭建的 3D 场景、角色或玩法…'
              : '继续描述你想调整的内容，例如「把跳跃手感调得更轻快一些」…')
          }
          className={cn(
            'w-full resize-none bg-transparent text-ink placeholder:text-ink-3 disabled:opacity-50',
            variant === 'hero'
              ? 'min-h-[76px] px-1.5 py-1 text-[14px] leading-relaxed'
              : 'min-h-[24px] px-1.5 py-1 text-[13.5px] leading-relaxed',
          )}
        />

        <div
          className={cn(
            'flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5',
            variant === 'hero' ? 'mt-2 px-0.5' : 'mt-1.5 px-0.5',
          )}
        >
          <div className="flex min-w-0 flex-wrap items-center gap-1">
            <input
              ref={fileRef}
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                loadImageFile(file);
                event.target.value = '';
              }}
            />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={disabled}
              className="inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-[12px] text-ink-2 transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
            >
              <ImagePlus size={14} />
              参考图
            </button>

            <AssetPickerPopover
              assets={assets}
              selectedIds={attachedIds}
              onToggle={onToggleAsset}
              loading={assetsLoading}
              side="top"
              align="start"
            >
              <button
                type="button"
                disabled={disabled}
                className={cn(
                  'inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-[12px] transition-colors disabled:opacity-40',
                  attachedAssets.length > 0
                    ? 'bg-accent/12 text-accent-ink hover:bg-accent/18'
                    : 'text-ink-2 hover:bg-hover hover:text-ink',
                )}
              >
                <AtSign size={13.5} />
                资产
                {attachedAssets.length > 0 ? (
                  <span className="rounded bg-accent/20 px-1 font-mono text-[10px] leading-4">
                    {attachedAssets.length}
                  </span>
                ) : null}
              </button>
            </AssetPickerPopover>
          </div>

          <div className="ml-auto flex shrink-0 items-center gap-2">
            <Tip label="模型配置（点击打开设置）" side="top">
              <button
                type="button"
                onClick={onOpenSettings}
                className="hidden h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-[11.5px] text-ink-3 transition-colors hover:bg-hover hover:text-ink-2 sm:inline-flex"
              >
                <Cpu size={12.5} />
                <span className="max-w-[130px] truncate font-mono">{modelName || '未配置模型'}</span>
              </button>
            </Tip>

            {running ? (
              <button
                type="button"
                onClick={onStop}
                disabled={stopping}
                className="inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-danger/30 bg-danger/12 px-3 text-[12.5px] font-medium text-danger transition-colors hover:bg-danger/18 disabled:opacity-50"
              >
                {stopping ? <Loader2 size={13} className="animate-spin" /> : <Square size={11.5} fill="currentColor" />}
                停止
              </button>
            ) : (
              <button
                type="button"
                onClick={onSend}
                disabled={!canSend}
                aria-label="发送"
                className={cn(
                  'inline-flex h-8 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-accent px-3 text-[12.5px] font-medium text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.18),0_8px_20px_-10px_rgba(99,102,241,0.9)] transition-all hover:bg-accent-soft disabled:bg-card-2 disabled:text-ink-3 disabled:shadow-none',
                  variant === 'chat' && 'w-8 px-0',
                )}
              >
                {sending ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <>
                    <ArrowUp size={15} strokeWidth={2.2} />
                    {variant === 'hero' ? <span>{canSendEmpty && !hasContent ? '开始搭建' : '发送'}</span> : null}
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        {dragOver ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center rounded-[inherit] border border-dashed border-accent/70 bg-accent/10 backdrop-blur-[2px]">
            <div className="flex items-center gap-2 text-[12.5px] font-medium text-accent-ink">
              <ImagePlus size={15} />
              松开以添加参考图
            </div>
          </div>
        ) : null}
      </div>

      <div className="mt-2 flex items-center justify-center gap-1.5 px-1 text-[10.5px] text-ink-3">
        <span>{footerHint ?? 'Enter 发送 · Shift + Enter 换行 · 支持粘贴或拖入参考图'}</span>
      </div>
    </div>
  );
}
