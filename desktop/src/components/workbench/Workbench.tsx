import type {
  AssetItem,
  BuildState,
  ProjectState,
  VersionEntry,
  WorkbenchView,
} from '../../types';
import { StagePane } from './StagePane';
import { AssetLibrary } from './AssetLibrary';
import { FilesInspector } from './FilesInspector';
import { BuildLogs } from './BuildLogs';

interface WorkbenchProps {
  view: WorkbenchView;
  project: ProjectState | null;
  build: BuildState | null;
  versions: VersionEntry[];
  previewBase: string;
  previewNonce: number;
  liveStage: string | null;
  running: boolean;
  nativePlaying: boolean;
  rebuilding: boolean;
  refreshKey: number;
  assets: AssetItem[];
  assetsLoading: boolean;
  onReloadPreview: () => void;
  onNativePlay: () => void;
  onRollback: (commit: string) => Promise<void>;
  onOpenGodot: () => void;
  onGoToView: (view: WorkbenchView) => void;
  onPreviewImage: (src: string, title: string) => void;
  onRefreshAssets: () => void | Promise<void>;
  onUploadAsset: (file: File, category: 'character' | 'vehicle' | 'environment' | 'prop') => Promise<AssetItem | null>;
  onDeleteAsset: (asset: AssetItem) => Promise<void>;
  onQuoteAsset: (asset: AssetItem) => void;
  onRebuild: () => void;
}

export function Workbench({
  view,
  project,
  build,
  versions,
  previewBase,
  previewNonce,
  liveStage,
  running,
  nativePlaying,
  rebuilding,
  refreshKey,
  assets,
  assetsLoading,
  onReloadPreview,
  onNativePlay,
  onRollback,
  onOpenGodot,
  onGoToView,
  onPreviewImage,
  onRefreshAssets,
  onUploadAsset,
  onDeleteAsset,
  onQuoteAsset,
  onRebuild,
}: WorkbenchProps) {
  const versionLabel = versions.find((entry) => entry.isCurrent)?.label ?? (versions.length > 0 ? `v${versions.length}` : null);

  return (
    <section className="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-panel">
      {view === 'stage' ? (
        <StagePane
          project={project}
          versions={versions}
          build={build}
          previewBase={previewBase}
          previewNonce={previewNonce}
          stage={liveStage}
          running={running}
          nativePlaying={nativePlaying}
          onReloadPreview={onReloadPreview}
          onNativePlay={onNativePlay}
          onRollback={onRollback}
          onOpenGodot={onOpenGodot}
          onGoToLogs={() => onGoToView('logs')}
          onPreviewImage={onPreviewImage}
        />
      ) : null}

      {view === 'assets' ? (
        <AssetLibrary
          assets={assets}
          loading={assetsLoading}
          onRefresh={onRefreshAssets}
          onUpload={onUploadAsset}
          onDelete={onDeleteAsset}
          onQuote={onQuoteAsset}
        />
      ) : null}

      {view === 'files' ? (
        <FilesInspector project={project} versions={versions} refreshKey={refreshKey} />
      ) : null}

      {view === 'logs' ? (
        <BuildLogs
          project={project}
          build={build}
          versionLabel={versionLabel}
          previewNonce={previewNonce}
          running={running}
          stage={liveStage}
          rebuilding={rebuilding}
          onPreviewImage={onPreviewImage}
          onGoToStage={() => onGoToView('stage')}
          onRebuild={onRebuild}
        />
      ) : null}
    </section>
  );
}
