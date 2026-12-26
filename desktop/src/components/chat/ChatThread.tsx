import { useEffect, useMemo, useRef } from 'react';
import { AlertCircle, AtSign, Sparkles } from 'lucide-react';
import type { AssetItem, LiveTurn, ProjectState, UiMessage, UiToolStep } from '../../types';
import {
  assetThumbnail,
  normalizeMessages,
  normalizePitchCard,
} from '../../lib/format';
import { cn } from '../../lib/utils';
import { BrandMark } from '../ui/BrandMark';
import { Markdown } from '../ui/Markdown';
import { ToolTraceGroup } from './ToolTraceGroup';
import { PitchApprovalCard } from './PitchApprovalCard';
import { TextShimmer } from '../prompt-kit/text-shimmer';
import { DotsLoader, PulseDotLoader } from '../prompt-kit/loader';
import { PromptSuggestion } from '../prompt-kit/prompt-suggestion';

const FOLLOW_UP_SUGGESTIONS = ['调整跳跃与移动手感', '换成黄昏氛围光照', '增加一个巡逻敌人'] as const;

interface ChatThreadProps {
  project: ProjectState;
  assets: AssetItem[];
  live: LiveTurn;
  optimistic: UiMessage[];
  traceOverrides?: Record<string, UiToolStep[]>;
  sseConnected: boolean;
  onApprove: (payload: { approved: boolean; feedback?: string; selectedFlavor?: string }) => Promise<void>;
  onPreviewImage: (src: string, title: string) => void;
  onQuickPrompt?: (text: string) => void;
  quickPromptBusy?: boolean;
}

function AssistantAvatar({ pulsing = false }: { pulsing?: boolean }) {
  return (
    <span
      className={cn(
        'mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-accent/25 bg-accent/12 text-accent-soft',
        pulsing && 'animate-pulse-soft',
      )}
    >
      <Sparkles size={12.5} />
    </span>
  );
}

function UserBubble({
  message,
  assets,
  onPreviewImage,
}: {
  message: UiMessage;
  assets: AssetItem[];
  onPreviewImage: (src: string, title: string) => void;
}) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[88%] rounded-2xl rounded-br-md border border-hairline bg-card px-3.5 py-2.5 shadow-[0_10px_28px_-22px_rgba(0,0,0,0.8)]">
        {message.imageUrl ? (
          <button
            type="button"
            onClick={() => onPreviewImage(message.imageUrl!, '参考图')}
            className="mb-2 block overflow-hidden rounded-xl border border-hairline bg-black/30 transition-opacity hover:opacity-92"
          >
            <img
              src={message.imageUrl}
              alt="参考图"
              className="max-h-44 w-auto max-w-full object-contain"
              onError={(event) => {
                (event.currentTarget.closest('button') as HTMLElement | null)?.style.setProperty('display', 'none');
              }}
            />
          </button>
        ) : null}

        {message.assets.length > 0 ? (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {message.assets.map((attachment) => {
              const known = assets.find((asset) => asset.id === attachment.id);
              const thumb = attachment.thumbnailUrl ?? assetThumbnail(known);
              return (
                <span
                  key={attachment.id}
                  className="inline-flex items-center gap-1 rounded-md border border-accent/25 bg-accent/10 py-0.5 pl-0.5 pr-1.5 text-[11px] text-accent-ink"
                >
                  {thumb ? (
                    <img src={thumb} alt="" className="h-4 w-4 rounded object-cover" />
                  ) : (
                    <AtSign size={10.5} />
                  )}
                  {attachment.name}
                </span>
              );
            })}
          </div>
        ) : null}

        {message.text ? (
          <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-ink">
            {message.text}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function AssistantBlock({
  message,
  assets,
  toolsOverride,
  onApprove,
  onPreviewImage,
}: {
  message: UiMessage;
  assets: AssetItem[];
  toolsOverride?: UiToolStep[];
  onApprove: ChatThreadProps['onApprove'];
  onPreviewImage: (src: string, title: string) => void;
}) {
  const tools = message.tools.length > 0 ? message.tools : toolsOverride ?? [];
  return (
    <div className="flex gap-2.5">
      <AssistantAvatar />
      <div className="min-w-0 flex-1 space-y-2.5">
        {tools.length > 0 ? (
          <ToolTraceGroup steps={tools} defaultOpen={false} onPreviewImage={onPreviewImage} />
        ) : null}
        {message.text ? (
          <div className="text-[13px] leading-[1.72] text-ink/95">
            <Markdown text={message.text} />
          </div>
        ) : null}
        {message.pitch ? (
          <PitchApprovalCard
            card={message.pitch}
            assets={assets}
            resolved={message.pitch.resolved ?? null}
            onApprove={onApprove}
          />
        ) : null}
      </div>
    </div>
  );
}

export function ChatThread({
  project,
  assets,
  live,
  optimistic,
  traceOverrides,
  sseConnected,
  onApprove,
  onPreviewImage,
  onQuickPrompt,
  quickPromptBusy = false,
}: ChatThreadProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickRef = useRef(true);

  const messages = useMemo(() => normalizeMessages(project.messages, assets), [project.messages, assets]);
  const pendingCard = useMemo(() => normalizePitchCard(project.pending_approval), [project.pending_approval]);

  const liveHasPitch = live.blocks.some((block) => block.kind === 'pitch');
  const persistedHasPending = useMemo(() => {
    if (!pendingCard) return false;
    return messages.some(
      (message) =>
        message.pitch && message.pitch.title === pendingCard.title && message.pitch.pitch === pendingCard.pitch,
    );
  }, [messages, pendingCard]);
  const showPendingCard = Boolean(pendingCard && !liveHasPitch && !persistedHasPending);

  const liveHasContent =
    live.running ||
    live.blocks.length > 0 ||
    Boolean(live.error) ||
    Boolean(live.doneMessage);

  const totalItems = messages.length + optimistic.length + (liveHasContent ? 1 : 0) + (showPendingCard ? 1 : 0);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 140;
  };

  // Keep pinned to bottom while streaming, unless the user scrolled up.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !stickRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages.length, optimistic.length, live, showPendingCard]);

  // When an approval card arrives (including after reload), bring it into view.
  const hasPendingApproval = Boolean(pendingCard);
  useEffect(() => {
    if (!hasPendingApproval) return;
    stickRef.current = true;
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [hasPendingApproval]);

  const stoppedStatus =
    live.doneStatus && !live.running && live.doneMessage && !/await|approval|pending|paused/i.test(live.doneStatus)
      ? live.doneStatus
      : null;

  const canSuggestFollowUps =
    Boolean(onQuickPrompt) &&
    !live.running &&
    !project.running &&
    !live.error &&
    !pendingCard &&
    !showPendingCard &&
    (project.last_build?.ok === true || project.status === 'ready') &&
    (messages.length > 0 || live.blocks.length > 0);

  return (
    <div
      ref={scrollRef}
      onScroll={handleScroll}
      className="min-h-0 flex-1 overflow-y-auto"
    >
      <div className="mx-auto flex w-full max-w-[780px] flex-col gap-5 px-5 py-6">
        {totalItems === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2.5 py-16 text-center">
            <BrandMark size={34} className="opacity-90" />
            <div className="mt-1 text-[14px] font-medium text-ink">开始描述你的第一个 3D 场景吧</div>
            <div className="max-w-[360px] text-[12px] leading-relaxed text-ink-3">
              例如：「做一个骑士在草地上收集金币的小关卡，加入跳跃和二段跳」。
              <br />
              Meshloom会先给出方向卡片，确认后再写入 Godot 工程并构建。
            </div>
          </div>
        ) : null}

        {messages.map((message) =>
          message.role === 'system' ? (
            <div key={message.id} className="flex justify-center">
              <span className="rounded-full border border-hairline bg-card/60 px-2.5 py-0.5 text-[10.5px] text-ink-3">
                {message.text}
              </span>
            </div>
          ) : message.role === 'user' ? (
            <UserBubble key={message.id} message={message} assets={assets} onPreviewImage={onPreviewImage} />
          ) : (
            <AssistantBlock
              key={message.id}
              message={message}
              assets={assets}
              toolsOverride={traceOverrides?.[`${project.id}:${message.id}`]}
              onApprove={onApprove}
              onPreviewImage={onPreviewImage}
            />
          ),
        )}

        {optimistic.map((message) => (
          <UserBubble key={message.id} message={message} assets={assets} onPreviewImage={onPreviewImage} />
        ))}

        {/* Live turn */}
        {liveHasContent ? (
          <div className="flex gap-2.5">
            <AssistantAvatar pulsing={live.running && live.blocks.length === 0} />
            <div className="min-w-0 flex-1 space-y-2.5">
              {live.blocks.map((block) => {
                if (block.kind === 'text') {
                  return (
                    <div key={block.id} className="text-[13px] leading-[1.72] text-ink/95">
                      <Markdown text={block.text} />
                      {live.running && block.id === live.blocks[live.blocks.length - 1]?.id ? (
                        <span className="ml-0.5 inline-block h-3.5 w-[2px] translate-y-0.5 animate-pulse-soft bg-accent-soft" />
                      ) : null}
                    </div>
                  );
                }
                if (block.kind === 'tools') {
                  return (
                    <ToolTraceGroup
                      key={block.id}
                      steps={block.steps}
                      onPreviewImage={onPreviewImage}
                    />
                  );
                }
                return (
                  <PitchApprovalCard
                    key={block.id}
                    card={block.card}
                    assets={assets}
                    resolved={block.resolved ?? null}
                    resolvedFeedback={block.feedback}
                    onApprove={onApprove}
                  />
                );
              })}

              {live.running ? (
                <div className="flex items-center gap-2 py-0.5 text-[12px] text-ink-2">
                  <PulseDotLoader size="sm" className="shrink-0 text-accent-soft" />
                  <TextShimmer className="min-w-0 truncate text-[12px]" duration={2.4} spread={18}>
                    {live.stage || 'Agent 正在思考…'}
                  </TextShimmer>
                  <DotsLoader size="sm" className="ml-0.5 shrink-0 text-ink-3/80" />
                </div>
              ) : null}

              {live.error ? (
                <div className="flex items-start gap-2 rounded-xl border border-danger/25 bg-danger/8 px-3 py-2.5 text-[12.5px] leading-relaxed text-danger">
                  <AlertCircle size={14} className="mt-0.5 shrink-0" />
                  <span className="break-words">{live.error}</span>
                </div>
              ) : null}

              {stoppedStatus ? (
                <div className="flex items-center gap-1.5 text-[11.5px] text-ink-3">
                  <span className="h-1 w-1 rounded-full bg-ink-3" />
                  {live.doneMessage}
                </div>
              ) : null}
            </div>
          </div>
        ) : null}

        {/* Pending approval restored from project state */}
        {showPendingCard && pendingCard ? (
          <div className="flex gap-2.5">
            <AssistantAvatar />
            <div className="min-w-0 flex-1">
              <PitchApprovalCard card={pendingCard} assets={assets} onApprove={onApprove} />
            </div>
          </div>
        ) : null}

        {/* Subtle follow-up ideas after a successful build */}
        {canSuggestFollowUps ? (
          <div className="animate-fade-up flex flex-wrap items-center gap-1.5 pl-[34px]">
            <span className="mr-0.5 inline-flex items-center gap-1 text-[11px] text-ink-3">
              <Sparkles size={11} className="text-accent-soft/90" />
              继续迭代
            </span>
            {FOLLOW_UP_SUGGESTIONS.map((suggestion) => (
              <PromptSuggestion
                key={suggestion}
                disabled={quickPromptBusy}
                onClick={() => onQuickPrompt?.(suggestion)}
              >
                {suggestion}
              </PromptSuggestion>
            ))}
          </div>
        ) : null}

        {/* Connection hint while running */}
        {!sseConnected && project.running ? (
          <div className="flex justify-center">
            <span className="rounded-full border border-warn/25 bg-warn/10 px-2.5 py-0.5 text-[10.5px] text-warn">
              实时连接中断，正在自动重连…
            </span>
          </div>
        ) : null}
      </div>
    </div>
  );
}
