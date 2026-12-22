import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import {
  Boxes,
  Check,
  CheckCircle2,
  Loader2,
  MessageSquare,
  Send,
  Sparkles,
  Zap,
} from 'lucide-react';
import type { AssetItem, PitchCardData } from '../../types';
import {
  assetThumbnail,
  findAssetMatch,
  heroLabel,
  kitLabel,
} from '../../lib/format';
import { errorMessage } from '../../lib/api';
import { cn } from '../../lib/utils';
import { btnBase, btnPrimary, btnSecondary, btnSize } from '../../lib/styles';
import { AssetThumb } from '../ui/AssetThumb';

interface PitchApprovalCardProps {
  card: PitchCardData;
  assets?: AssetItem[];
  resolved?: 'approved' | 'feedback' | null;
  resolvedFeedback?: string;
  onApprove: (payload: { approved: boolean; feedback?: string; selectedFlavor?: string }) => Promise<void>;
}

function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="ml-0.5 inline-flex h-4 items-center rounded border border-white/20 bg-white/10 px-1 font-mono text-[9px] font-medium leading-none text-white/80">
      {children}
    </kbd>
  );
}

export function PitchApprovalCard({
  card,
  assets = [],
  resolved = null,
  resolvedFeedback,
  onApprove,
}: PitchApprovalCardProps) {
  const [selectedFlavor, setSelectedFlavor] = useState<string | null>(null);
  const [mode, setMode] = useState<'idle' | 'feedback'>('idle');
  const [feedback, setFeedback] = useState('');
  const [submitting, setSubmitting] = useState<'approve' | 'feedback' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const flavorsLabelId = useId();

  const isMac =
    typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const modLabel = isMac ? '⌘' : 'Ctrl';

  const heroAsset = findAssetMatch(card.hero, assets);
  const heroThumb = heroAsset ? assetThumbnail(heroAsset) : undefined;
  const heroName = heroAsset?.zh_name || heroAsset?.name || heroLabel(card.hero);
  const kitName = kitLabel(card.kit);
  const credits = Math.max(0, Math.round(card.estimated_credits || 0));
  const provider3d = (card.provider_3d ?? '').trim().toLowerCase();
  const provider3dLabel = (card.provider_3d_label ?? '').trim();
  const isSelfHosted3d = provider3d === 'hunyuan3d' || provider3d === 'custom';
  const creditBadge = isSelfHosted3d
    ? { text: `${provider3dLabel || '自部署 3D'} · 0 积分`, tone: 'border-ok/25 bg-ok/10 text-ok' }
    : credits > 0
      ? {
          text: provider3dLabel ? `${provider3dLabel} · ~${credits} 积分` : `预计 ${credits} 积分`,
          tone: 'border-warn/25 bg-warn/10 text-warn',
        }
      : { text: '复用内置素材 · 0 积分', tone: 'border-hairline bg-card-2 text-ink-3' };

  const submitApprove = async () => {
    if (submitting || resolved) return;
    setSubmitting('approve');
    setError(null);
    try {
      await onApprove({ approved: true, selectedFlavor: selectedFlavor ?? undefined });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(null);
    }
  };

  const submitFeedback = async () => {
    if (submitting || resolved) return;
    const text = feedback.trim();
    if (!text) {
      setError('请先写下你想调整的方向');
      return;
    }
    setSubmitting('feedback');
    setError(null);
    try {
      await onApprove({
        approved: false,
        feedback: text,
        selectedFlavor: selectedFlavor ?? undefined,
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(null);
    }
  };

  // Keep the expanded feedback editor + submit button fully visible inside the chat scroll container.
  useEffect(() => {
    if (mode !== 'feedback') return;
    const card = cardRef.current;
    if (!card) return;
    const raf = window.requestAnimationFrame(() => {
      card.scrollIntoView({ block: 'end', behavior: 'smooth' });
    });
    const timer = window.setTimeout(() => {
      card.scrollIntoView({ block: 'end', behavior: 'smooth' });
    }, 80);
    return () => {
      window.cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
  }, [mode]);

  // Keyboard polish: Cmd/Ctrl+Enter confirms (or sends feedback), Esc exits feedback mode.
  useEffect(() => {
    if (resolved || !card.requires_approval) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && mode === 'feedback') {
        event.preventDefault();
        setMode('idle');
        setError(null);
        return;
      }
      if (event.key !== 'Enter' || !(event.metaKey || event.ctrlKey)) return;
      const active = document.activeElement as HTMLElement | null;
      const insideCard = Boolean(active && cardRef.current?.contains(active));
      const editing = Boolean(
        active &&
          (active.tagName === 'INPUT' ||
            active.tagName === 'TEXTAREA' ||
            active.tagName === 'SELECT' ||
            active.isContentEditable),
      );
      // Don't hijack the shortcut while the user is typing elsewhere (e.g. the chat composer).
      if (!insideCard && editing) return;
      event.preventDefault();
      if (submitting) return;
      if (mode === 'feedback') {
        if (feedback.trim()) void submitFeedback();
      } else {
        void submitApprove();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [resolved, card.requires_approval, mode, submitting, feedback, selectedFlavor, onApprove]);

  return (
    <div
      ref={cardRef}
      aria-busy={submitting !== null}
      className={cn(
        'relative overflow-hidden rounded-2xl border border-hairline bg-card p-4 shadow-[0_22px_54px_-32px_rgba(0,0,0,0.85)] transition-colors duration-200',
        resolved === 'approved' && 'border-ok/25',
        resolved === 'feedback' && 'border-hairline-strong',
      )}
    >
      {/* Subtle ambient top hairline */}
      <div
        className={cn(
          'pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent to-transparent transition-colors duration-300',
          resolved === 'approved' ? 'via-ok/70' : resolved === 'feedback' ? 'via-ink-3/60' : 'via-accent/80',
        )}
      />
      <div
        className={cn(
          'pointer-events-none absolute -top-24 left-1/2 h-40 w-[78%] -translate-x-1/2 rounded-full bg-accent/12 blur-3xl transition-opacity duration-300',
          resolved && 'opacity-40',
        )}
      />

      <div className="relative">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <span
              className={cn(
                'flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border transition-colors',
                resolved === 'approved'
                  ? 'border-ok/25 bg-ok/10 text-ok'
                  : 'border-accent/25 bg-accent/12 text-accent-soft',
              )}
            >
              {resolved === 'approved' ? <CheckCircle2 size={14} /> : <Sparkles size={14} />}
            </span>
            <div className="min-w-0">
              <div className="truncate text-[13.5px] font-semibold tracking-tight text-ink">
                {card.title || '方向确认'}
              </div>
              <div className="text-[10.5px] text-ink-3">确认方向后开始写入 Godot 工程</div>
            </div>
          </div>
          <span
            className={cn(
              'inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] font-medium',
              creditBadge.tone,
            )}
          >
            <Zap size={10.5} />
            {creditBadge.text}
          </span>
        </div>

        {/* Meta cells */}
        <div className="mt-3.5 grid grid-cols-2 gap-2">
          <div className="rounded-xl border border-hairline bg-canvas/40 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-ink-3">主视觉来源</div>
            <div className="mt-1.5 flex min-w-0 items-center gap-2">
              <AssetThumb
                src={heroThumb}
                alt={heroName}
                iconSize={13}
                className="h-7 w-7 shrink-0 rounded-md border border-hairline bg-card-2"
              />
              <span className="truncate text-[12px] font-medium text-ink">{heroName}</span>
            </div>
          </div>
          <div className="rounded-xl border border-hairline bg-canvas/40 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-ink-3">选用素材包</div>
            <div className="mt-1.5 flex min-w-0 items-center gap-2">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-hairline bg-card-2 text-ink-2">
                <Boxes size={13} />
              </span>
              <span className="truncate text-[12px] font-medium text-ink">{kitName}</span>
            </div>
          </div>
        </div>

        {/* Pitch */}
        {card.pitch ? (
          <p className="mt-3.5 text-[13px] leading-relaxed text-ink">{card.pitch}</p>
        ) : null}

        {/* Flavor chips */}
        {card.flavors.length > 0 ? (
          <div className="mt-3.5">
            <div
              id={flavorsLabelId}
              className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-ink-3"
            >
              风格倾向
            </div>
            <div
              role="group"
              aria-labelledby={flavorsLabelId}
              className="flex flex-wrap gap-1.5"
            >
              {card.flavors.map((flavor) => {
                const active = selectedFlavor === flavor;
                return (
                  <button
                    key={flavor}
                    type="button"
                    aria-pressed={active}
                    disabled={Boolean(resolved) || submitting !== null}
                    onClick={() => setSelectedFlavor(active ? null : flavor)}
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11.5px] transition-all duration-150 disabled:opacity-60',
                      active
                        ? 'border-accent/60 bg-accent/15 text-accent-ink shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]'
                        : 'border-hairline bg-card-2 text-ink-2 hover:border-hairline-strong hover:text-ink',
                    )}
                  >
                    {active ? <Check size={11} strokeWidth={2.6} /> : null}
                    {flavor}
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}

        {/* Feedback editor */}
        {mode === 'feedback' && !resolved ? (
          <div className="mt-3.5">
            <textarea
              autoFocus
              aria-label="调整意见"
              rows={2}
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
              placeholder="想调整什么？例如：换成夜晚场景、主角换成骑士、节奏再快一点…"
              className="w-full resize-none rounded-xl border border-hairline bg-canvas/60 p-2.5 text-[12.5px] leading-relaxed text-ink placeholder:text-ink-3 transition-colors focus:border-accent/50"
            />
          </div>
        ) : null}

        {error ? (
          <div role="alert" aria-live="polite" className="mt-2.5 text-[11.5px] text-danger">
            {error}
          </div>
        ) : null}

        {/* Footer */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div
            aria-live="polite"
            className="min-w-0 flex-1 text-[10.5px] leading-relaxed text-ink-3"
          >
            {resolved === 'feedback' ? (
              <span className="inline-flex items-center gap-1.5 text-ink-2">
                <MessageSquare size={12} />
                已发送调整意见{resolvedFeedback ? `：${resolvedFeedback}` : ''}
              </span>
            ) : resolved === 'approved' ? (
              <span className="inline-flex items-center gap-1.5 text-ok">
                <CheckCircle2 size={12.5} />
                {card.requires_approval ? '已确认方向，开始搭建' : '已按设置自动确认方向'}
              </span>
            ) : !card.requires_approval ? (
              '当前设置已自动确认方向'
            ) : mode === 'feedback' ? (
              <span className="inline-flex items-center gap-1">
                <Kbd>{modLabel}↵</Kbd>
                <span>发送调整</span>
                <span className="text-ink-3/50">·</span>
                <Kbd>Esc</Kbd>
                <span>取消</span>
              </span>
            ) : (
              <span className="inline-flex flex-wrap items-center gap-1">
                <span>{selectedFlavor ? `已选风格：${selectedFlavor}` : '选择一个风格倾向，或直接开始搭建'}</span>
                <span className="hidden text-ink-3/50 sm:inline">·</span>
                <span className="hidden items-center gap-1 sm:inline-flex">
                  <Kbd>{modLabel}↵</Kbd>
                  <span>快捷确认</span>
                </span>
              </span>
            )}
          </div>

          {resolved ? null : !card.requires_approval ? null : mode === 'feedback' ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={submitting !== null}
                aria-keyshortcuts="Escape"
                onClick={() => {
                  setMode('idle');
                  setError(null);
                }}
                className={cn(btnBase, btnSecondary, btnSize.sm)}
              >
                取消
              </button>
              <button
                type="button"
                disabled={submitting !== null || !feedback.trim()}
                aria-keyshortcuts="Meta+Enter Control+Enter"
                onClick={() => void submitFeedback()}
                className={cn(btnBase, btnPrimary, btnSize.sm)}
              >
                {submitting === 'feedback' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Send size={12.5} />
                )}
                发送调整
                <Kbd>{modLabel}↵</Kbd>
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => {
                  setMode('feedback');
                  setError(null);
                  window.requestAnimationFrame(() => {
                    cardRef.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
                  });
                }}
                className={cn(btnBase, btnSecondary, btnSize.sm)}
              >
                <MessageSquare size={12.5} />
                继续调整
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                aria-keyshortcuts="Meta+Enter Control+Enter"
                onClick={() => void submitApprove()}
                className={cn(btnBase, btnPrimary, btnSize.sm)}
              >
                {submitting === 'approve' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Sparkles size={12.5} />
                )}
                开始搭建
                <Kbd>{modLabel}↵</Kbd>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
