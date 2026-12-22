import { useState } from 'react';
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

  const heroAsset = findAssetMatch(card.hero, assets);
  const heroThumb = heroAsset ? assetThumbnail(heroAsset) : undefined;
  const heroName = heroAsset?.zh_name || heroAsset?.name || heroLabel(card.hero);
  const kitName = kitLabel(card.kit);
  const credits = Math.max(0, Math.round(card.estimated_credits || 0));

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

  return (
    <div className="relative overflow-hidden rounded-2xl border border-hairline bg-card p-4 shadow-[0_22px_54px_-32px_rgba(0,0,0,0.85)]">
      {/* Subtle ambient top hairline */}
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-accent/80 to-transparent" />
      <div className="pointer-events-none absolute -top-24 left-1/2 h-40 w-[78%] -translate-x-1/2 rounded-full bg-accent/12 blur-3xl" />

      <div className="relative">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-accent/25 bg-accent/12 text-accent-soft">
              <Sparkles size={14} />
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
              credits > 0
                ? 'border-warn/25 bg-warn/10 text-warn'
                : 'border-hairline bg-card-2 text-ink-3',
            )}
          >
            <Zap size={10.5} />
            {credits > 0 ? `预计 ${credits} Meshy credits` : '无需 Meshy credits'}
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
            <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-ink-3">风格倾向</div>
            <div className="flex flex-wrap gap-1.5">
              {card.flavors.map((flavor) => {
                const active = selectedFlavor === flavor;
                return (
                  <button
                    key={flavor}
                    type="button"
                    disabled={Boolean(resolved) || submitting !== null}
                    onClick={() => setSelectedFlavor(active ? null : flavor)}
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11.5px] transition-colors disabled:opacity-60',
                      active
                        ? 'border-accent/60 bg-accent/15 text-accent-ink'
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
              rows={2}
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
              placeholder="想调整什么？例如：换成夜晚场景、主角换成骑士、节奏再快一点…"
              className="w-full resize-none rounded-xl border border-hairline bg-canvas/60 p-2.5 text-[12.5px] leading-relaxed text-ink placeholder:text-ink-3 focus:border-accent/50"
            />
          </div>
        ) : null}

        {error ? <div className="mt-2.5 text-[11.5px] text-danger">{error}</div> : null}

        {/* Footer */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0 flex-1 text-[10.5px] leading-relaxed text-ink-3">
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
            ) : card.requires_approval ? (
              selectedFlavor ? `已选风格：${selectedFlavor}` : '选择一个风格倾向，或直接开始搭建'
            ) : (
              '当前设置已自动确认方向'
            )}
          </div>

          {resolved ? null : !card.requires_approval ? null : mode === 'feedback' ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={submitting !== null}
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
                onClick={() => void submitFeedback()}
                className={cn(btnBase, btnPrimary, btnSize.sm)}
              >
                {submitting === 'feedback' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Send size={12.5} />
                )}
                发送调整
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
                }}
                className={cn(btnBase, btnSecondary, btnSize.sm)}
              >
                <MessageSquare size={12.5} />
                继续调整
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => void submitApprove()}
                className={cn(btnBase, btnPrimary, btnSize.sm)}
              >
                {submitting === 'approve' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Sparkles size={12.5} />
                )}
                开始搭建
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
