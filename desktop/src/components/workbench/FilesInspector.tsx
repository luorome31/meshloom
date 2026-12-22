import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import {
  Box,
  Check,
  ChevronDown,
  ChevronRight,
  FileCode2,
  FileDiff,
  FileText,
  Folder,
  FolderOpen,
  Image as ImageIcon,
  RefreshCw,
  X,
} from 'lucide-react';
import type { DiffLine, FileNode, ProjectState, VersionEntry } from '../../types';
import { api, errorMessage } from '../../lib/api';
import {
  normalizeFileTree,
  parseDiff,
} from '../../lib/format';
import { cn } from '../../lib/utils';
import { menuContent, menuItem } from '../../lib/styles';
import { Tip } from '../ui/Tooltip';
import { CodeBlock } from '../prompt-kit/code-block';
import { TextDotsLoader } from '../prompt-kit/loader';

interface FilesInspectorProps {
  project: ProjectState | null;
  versions: VersionEntry[];
  refreshKey: number;
}

function flattenFiles(nodes: FileNode[], out: string[] = []): string[] {
  for (const node of nodes) {
    if (node.type === 'file') out.push(node.path);
    else if (node.children) flattenFiles(node.children, out);
  }
  return out;
}

const BINARY_EXT_RE =
  /\.(ttf|otf|woff2?|glb|gltf|bin|png|jpe?g|webp|gif|bmp|ico|wav|mp3|ogg|flac|wasm|pck|zip|so|dll|exe|pdf)$/i;

function isBinaryPath(path: string): boolean {
  return BINARY_EXT_RE.test(path);
}

function binaryTypeLabel(path: string): string {
  const ext = path.split('.').pop()?.toLowerCase() ?? '';
  if (['ttf', 'otf', 'woff', 'woff2'].includes(ext)) return '字体文件';
  if (['glb', 'gltf'].includes(ext)) return '3D 模型';
  if (['obj', 'fbx'].includes(ext)) return '3D 模型';
  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'ico'].includes(ext)) return '图片';
  if (['wav', 'mp3', 'ogg', 'flac'].includes(ext)) return '音频';
  if (ext === 'wasm') return 'WebAssembly 模块';
  if (ext === 'pck') return 'Godot 资源包';
  if (ext === 'bin') return '二进制数据';
  return '二进制文件';
}

function formatBytes(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function pickDefaultFile(files: string[]): string | null {
  if (files.length === 0) return null;
  const find = (pred: (path: string) => boolean) => files.find(pred);
  return (
    find((path) => path === 'scripts/main.gd') ??
    find((path) => /(^|\/)scripts\/main\.gd$/i.test(path)) ??
    find((path) => /\.gd$/i.test(path)) ??
    find((path) => path === 'scenes/main.tscn') ??
    find((path) => /(^|\/)scenes\/main\.tscn$/i.test(path)) ??
    find((path) => path === 'project.godot') ??
    find((path) => /(^|\/)project\.godot$/i.test(path)) ??
    find((path) => !isBinaryPath(path)) ??
    files[0] ??
    null
  );
}

function fileIcon(path: string): ReactNode {
  if (/\.(gd)$/i.test(path)) return <FileCode2 size={12.5} className="text-accent-soft/85" />;
  if (/\.(tscn|tres|godot|cfg|import)$/i.test(path)) return <FileText size={12.5} className="text-ink-3" />;
  if (/\.(png|jpe?g|webp|svg|bmp)$/i.test(path)) return <ImageIcon size={12.5} className="text-ink-3" />;
  if (/\.(glb|gltf|obj|fbx)$/i.test(path)) return <Box size={12.5} className="text-warn/80" />;
  return <FileText size={12.5} className="text-ink-3" />;
}

const GD_KEYWORDS = new Set([
  'func',
  'var',
  'const',
  'extends',
  'class_name',
  'signal',
  'enum',
  'static',
  'if',
  'elif',
  'else',
  'for',
  'while',
  'match',
  'return',
  'await',
  'yield',
  'pass',
  'break',
  'continue',
  'and',
  'or',
  'not',
  'in',
  'is',
  'as',
  'true',
  'false',
  'null',
  'self',
  'super',
  'preload',
  'load',
  'onready',
  'export',
  'class',
  'assert',
  'breakpoint',
]);

const GD_TOKEN_RE =
  /(#.*$)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(@[A-Za-z_]\w*)|\b([A-Za-z_]\w*)\b|(\b\d+(?:\.\d+)?\b)|(\$[A-Za-z0-9_/]+|%[A-Za-z_]\w*)/g;

function highlightGdLine(line: string): ReactNode {
  const out: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  GD_TOKEN_RE.lastIndex = 0;
  while ((match = GD_TOKEN_RE.exec(line)) !== null) {
    if (match.index > last) out.push(line.slice(last, match.index));
    const [token, comment, str, annotation, word, num, nodePath] = match;
    if (comment) {
      out.push(<span key={key++} className="italic text-ink-3">{comment}</span>);
    } else if (str) {
      out.push(<span key={key++} className="text-ok/90">{str}</span>);
    } else if (annotation) {
      out.push(<span key={key++} className="text-warn/90">{annotation}</span>);
    } else if (word) {
      out.push(
        <span key={key++} className={GD_KEYWORDS.has(word) ? 'text-accent-soft' : 'text-ink'}>
          {word}
        </span>,
      );
    } else if (num) {
      out.push(<span key={key++} className="text-warn/90">{num}</span>);
    } else if (nodePath) {
      out.push(<span key={key++} className="text-accent-ink">{nodePath}</span>);
    } else {
      out.push(token);
    }
    last = match.index + token.length;
  }
  if (last < line.length) out.push(line.slice(last));
  return out;
}

function highlightSceneLine(line: string): ReactNode {
  const trimmed = line.trim();
  if (trimmed.startsWith(';') || trimmed.startsWith('#')) {
    return <span className="italic text-ink-3">{line}</span>;
  }
  if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
    return <span className="text-accent-soft">{line}</span>;
  }
  const out: ReactNode[] = [];
  const re = /("[^"]*")|(\b(?:true|false|null)\b|\b\d+(?:\.\d+)?\b)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = re.exec(line)) !== null) {
    if (match.index > last) out.push(line.slice(last, match.index));
    out.push(
      <span key={key++} className={match[1] ? 'text-ok/90' : 'text-warn/90'}>
        {match[0]}
      </span>,
    );
    last = match.index + match[0].length;
  }
  if (last < line.length) out.push(line.slice(last));
  return out;
}

function highlightLine(line: string, path: string): ReactNode {
  if (/\.(gd)$/i.test(path)) return highlightGdLine(line);
  if (/\.(tscn|tres|godot|cfg|import)$/i.test(path)) return highlightSceneLine(line);
  return line;
}

function languageForPath(path: string): string {
  if (/\.gd$/i.test(path)) return 'GDScript';
  if (/\.tscn$/i.test(path)) return 'Godot Scene';
  if (/\.tres$/i.test(path)) return 'Godot Resource';
  if (/\.(godot|cfg|import)$/i.test(path)) return 'Godot Config';
  if (/\.json$/i.test(path)) return 'JSON';
  if (/\.md$/i.test(path)) return 'Markdown';
  if (/\.(glsl|gdshader)$/i.test(path)) return 'Shader';
  if (/\.(png|jpe?g|webp|svg)$/i.test(path)) return 'Image';
  const ext = path.split('.').pop();
  return ext && ext !== path ? ext.toUpperCase() : 'Text';
}

function TreeRow({
  node,
  depth,
  expanded,
  onToggle,
  selectedPath,
  onSelect,
}: {
  node: FileNode;
  depth: number;
  expanded: Record<string, boolean>;
  onToggle: (path: string) => void;
  selectedPath: string | null;
  onSelect: (path: string) => void;
}) {
  const pad = 8 + depth * 12;

  if (node.type === 'dir') {
    const isOpen = expanded[node.path] !== false;
    return (
      <div>
        <button
          type="button"
          onClick={() => onToggle(node.path)}
          title={node.path}
          className="flex h-7 w-full items-center gap-1 rounded-md pr-2 text-left text-[12px] text-ink-2 transition-colors hover:bg-hover hover:text-ink"
          style={{ paddingLeft: pad }}
        >
          {isOpen ? (
            <ChevronDown size={12} className="shrink-0 text-ink-3" />
          ) : (
            <ChevronRight size={12} className="shrink-0 text-ink-3" />
          )}
          {isOpen ? (
            <FolderOpen size={13} className="shrink-0 text-ink-3" />
          ) : (
            <Folder size={13} className="shrink-0 text-ink-3" />
          )}
          <span className="truncate font-medium">{node.name}</span>
        </button>
        {isOpen && node.children
          ? node.children.map((child) => (
              <TreeRow
                key={child.path}
                node={child}
                depth={depth + 1}
                expanded={expanded}
                onToggle={onToggle}
                selectedPath={selectedPath}
                onSelect={onSelect}
              />
            ))
          : null}
      </div>
    );
  }

  const active = selectedPath === node.path;
  return (
    <button
      type="button"
      onClick={() => onSelect(node.path)}
      className={cn(
        'flex h-7 w-full items-center gap-1.5 rounded-md pr-2 text-left text-[12px] transition-colors',
        active ? 'bg-active font-medium text-ink' : 'text-ink-2 hover:bg-hover hover:text-ink',
      )}
      style={{ paddingLeft: pad + 14 }}
      title={node.path}
    >
      {fileIcon(node.path)}
      <span className="truncate">{node.name}</span>
    </button>
  );
}

export function FilesInspector({ project, versions, refreshKey }: FilesInspectorProps) {
  const [tree, setTree] = useState<FileNode[]>([]);
  const [treeLoading, setTreeLoading] = useState(false);
  const [treeError, setTreeError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [content, setContent] = useState<string>('');
  const [fileBinary, setFileBinary] = useState(false);
  const [fileSize, setFileSize] = useState<number | null>(null);
  const [fileLoading, setFileLoading] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const [mode, setMode] = useState<'file' | 'diff'>('file');
  const [diffCommit, setDiffCommit] = useState<string>('');
  const [diffText, setDiffText] = useState<string>('');
  const [diffLoading, setDiffLoading] = useState(false);
  const [diffError, setDiffError] = useState<string | null>(null);
  const projectIdRef = useRef<string | null>(null);

  const projectId = project?.id ?? null;
  const currentVersion = useMemo(
    () => versions.find((entry) => entry.isCurrent) ?? versions[versions.length - 1] ?? null,
    [versions],
  );
  const selectedVersion = useMemo(
    () => versions.find((entry) => entry.commit === diffCommit) ?? currentVersion,
    [versions, diffCommit, currentVersion],
  );

  const loadTree = useCallback(async () => {
    if (!projectId) return;
    setTreeLoading(true);
    setTreeError(null);
    try {
      const raw = await api.getFiles(projectId);
      const next = normalizeFileTree(raw);
      if (projectIdRef.current !== projectId) return;
      setTree(next);
      const files = flattenFiles(next);
      setSelectedPath((prev) => {
        if (prev && files.includes(prev)) return prev;
        return pickDefaultFile(files);
      });
    } catch (err) {
      if (projectIdRef.current === projectId) setTreeError(errorMessage(err));
    } finally {
      if (projectIdRef.current === projectId) setTreeLoading(false);
    }
  }, [projectId]);

  // Reset when switching projects
  useEffect(() => {
    projectIdRef.current = projectId;
    setTree([]);
    setTreeError(null);
    setExpanded({});
    setSelectedPath(null);
    setContent('');
    setFileBinary(false);
    setFileSize(null);
    setFileError(null);
    setDiffText('');
    setDiffError(null);
    setMode('file');
    setDiffCommit('');
    if (projectId) void loadTree();
  }, [projectId, loadTree]);

  // Reload tree when build/run updates files
  useEffect(() => {
    if (!projectId || refreshKey === 0) return;
    void loadTree();
  }, [refreshKey, projectId, loadTree]);

  // Default diff commit
  useEffect(() => {
    if (!diffCommit && currentVersion?.commit) setDiffCommit(currentVersion.commit);
    if (diffCommit && versions.length > 0 && !versions.some((entry) => entry.commit === diffCommit)) {
      setDiffCommit(currentVersion?.commit ?? '');
    }
  }, [diffCommit, currentVersion, versions]);

  // Load file content
  const selectedPathRef = useRef<string | null>(null);
  selectedPathRef.current = selectedPath;
  const loadFile = useCallback(
    async (path: string) => {
      if (!projectId) return;
      const pathIsBinary = isBinaryPath(path);
      setFileLoading(true);
      setFileError(null);
      setFileBinary(pathIsBinary);
      setFileSize(null);
      if (pathIsBinary) {
        setContent('');
      }
      try {
        const res = await api.getFile(projectId, path);
        if (projectIdRef.current !== projectId || selectedPathRef.current !== path) return;
        const binary = Boolean(res.binary) || pathIsBinary;
        setFileBinary(binary);
        const reportedSize = typeof res.size === 'number' ? res.size : typeof res.size_bytes === 'number' ? res.size_bytes : null;
        if (binary) {
          setContent('');
          const size =
            reportedSize ??
            (res.content ? new Blob([res.content]).size : null);
          setFileSize(size);
        } else {
          setContent(res.content ?? '');
          setFileSize(reportedSize);
        }
      } catch (err) {
        if (projectIdRef.current === projectId && selectedPathRef.current === path) {
          if (pathIsBinary) {
            setFileBinary(true);
            setContent('');
          } else {
            setFileError(errorMessage(err));
            setContent('');
          }
        }
      } finally {
        if (projectIdRef.current === projectId && selectedPathRef.current === path) setFileLoading(false);
      }
    },
    [projectId],
  );

  useEffect(() => {
    if (!selectedPath) {
      setContent('');
      setFileBinary(false);
      setFileSize(null);
      setFileError(null);
      return;
    }
    void loadFile(selectedPath);
  }, [selectedPath, refreshKey, loadFile]);

  // Load diff
  useEffect(() => {
    if (!projectId || mode !== 'diff' || !selectedVersion?.commit) return;
    let cancelled = false;
    setDiffLoading(true);
    setDiffError(null);
    api
      .getDiff(projectId, selectedVersion.commit)
      .then((res) => {
        if (cancelled) return;
        setDiffText(res.diff ?? '');
      })
      .catch((err) => {
        if (cancelled) return;
        setDiffError(errorMessage(err));
        setDiffText('');
      })
      .finally(() => {
        if (!cancelled) setDiffLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, mode, selectedVersion?.commit, refreshKey]);

  const diffLines = useMemo<DiffLine[]>(() => parseDiff(diffText), [diffText]);
  const lineCount = useMemo(() => (content ? content.split('\n').length : 0), [content]);
  const codeLines = useMemo(() => (content ? content.split('\n') : []), [content]);
  const selectedIsBinary = Boolean(selectedPath && (fileBinary || isBinaryPath(selectedPath)));

  const handleSelectFile = (path: string) => {
    setSelectedPath(path);
    setMode('file');
  };

  if (!project) {
    return (
      <div className="relative flex h-full flex-col items-center justify-center overflow-hidden px-8 text-center">
        <div className="studio-grid pointer-events-none absolute inset-0 opacity-40 mask-fade-edges" />
        <div className="relative flex flex-col items-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card text-ink-2">
            <FileCode2 size={20} />
          </span>
          <div className="mt-4 text-[14px] font-medium text-ink">工程文件</div>
          <p className="mt-1.5 max-w-[300px] text-[12px] leading-relaxed text-ink-3">
            选择或新建项目后，可以在这里浏览 work/ 目录、查看 GDScript 与场景源码，并对比每次构建的 Git 版本差异。
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0">
      {/* File tree */}
      <aside className="flex w-[184px] shrink-0 flex-col border-r border-hairline bg-panel/50">
        <div className="flex h-10 shrink-0 items-center justify-between border-b border-hairline pl-3 pr-2">
          <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-3">work/</span>
          <Tip label="刷新文件树" side="bottom">
            <button
              type="button"
              aria-label="刷新文件树"
              onClick={() => void loadTree()}
              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink"
            >
              <RefreshCw size={12} className={cn(treeLoading && 'animate-spin')} />
            </button>
          </Tip>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-1 py-1.5">
          {treeLoading && tree.length === 0 ? (
            <div className="space-y-2 px-2 pt-1.5">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="skeleton h-2.5 rounded" style={{ width: `${52 + ((i * 17) % 38)}%` }} />
              ))}
            </div>
          ) : treeError && tree.length === 0 ? (
            <div className="px-2 py-3 text-[11px] leading-relaxed text-danger">
              {treeError}
              <button
                type="button"
                onClick={() => void loadTree()}
                className="mt-1.5 block text-accent-soft hover:text-accent-ink"
              >
                重试
              </button>
            </div>
          ) : tree.length === 0 ? (
            <div className="px-2 py-3 text-[11px] leading-relaxed text-ink-3">work/ 目录为空</div>
          ) : (
            tree.map((node) => (
              <TreeRow
                key={node.path}
                node={node}
                depth={0}
                expanded={expanded}
                onToggle={(path) => setExpanded((prev) => ({ ...prev, [path]: prev[path] === false }))}
                selectedPath={selectedPath}
                onSelect={handleSelectFile}
              />
            ))
          )}
        </div>
      </aside>

      {/* Main viewer */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Toolbar */}
        <div className="flex h-10 shrink-0 items-center gap-2 border-b border-hairline bg-panel/60 px-2.5">
          {mode === 'file' ? (
            <div className="flex min-w-0 flex-1 items-center gap-1.5 text-[11.5px] text-ink-2">
              {selectedIsBinary ? (
                <Box size={13} className="shrink-0 text-warn/80" />
              ) : (
                <FileCode2 size={13} className="shrink-0 text-ink-3" />
              )}
              <span className="truncate font-mono" title={selectedPath ?? undefined}>
                {selectedPath ?? '未选择文件'}
              </span>
              {selectedIsBinary ? (
                <span className="shrink-0 font-mono text-[10px] text-ink-3">· {formatBytes(fileSize)}</span>
              ) : lineCount > 0 ? (
                <span className="shrink-0 font-mono text-[10px] text-ink-3">· {lineCount} 行</span>
              ) : null}
            </div>
          ) : (
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <span className="flex shrink-0 items-center gap-1.5 text-[11.5px] text-ink-2">
                <FileDiff size={13} className="text-ink-3" />
                版本差异
              </span>
              <DropdownMenu.Root>
                <DropdownMenu.Trigger asChild>
                  <button
                    type="button"
                    disabled={versions.length === 0}
                    className="inline-flex h-7 min-w-0 items-center gap-1.5 rounded-lg border border-hairline bg-card px-2 text-[11.5px] text-ink-2 transition-colors hover:border-hairline-strong hover:text-ink disabled:opacity-40"
                  >
                    <span className="font-mono font-medium text-ink">{selectedVersion?.label ?? 'v0'}</span>
                    {selectedVersion?.short ? (
                      <span className="font-mono text-[10.5px] text-ink-3">{selectedVersion.short}</span>
                    ) : null}
                    <ChevronDown size={11} className="text-ink-3" />
                  </button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content
                    align="start"
                    sideOffset={6}
                    collisionPadding={8}
                    className={cn(menuContent, 'max-h-[300px] w-[280px] overflow-y-auto')}
                  >
                    {[...versions].reverse().map((entry) => (
                      <DropdownMenu.Item
                        key={entry.commit || entry.label}
                        className={cn(menuItem, 'items-start gap-2 py-1.5')}
                        onSelect={() => setDiffCommit(entry.commit)}
                      >
                        <span
                          className={cn(
                            'mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border',
                            selectedVersion?.commit === entry.commit
                              ? 'border-accent bg-accent text-white'
                              : 'border-hairline-strong text-transparent',
                          )}
                        >
                          <Check size={10} strokeWidth={3} />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="font-mono text-[11.5px] font-medium text-ink">{entry.label}</span>
                            <span className="font-mono text-[10px] text-ink-3">{entry.short}</span>
                            {entry.isCurrent ? (
                              <span className="ml-auto rounded-full border border-ok/25 bg-ok/10 px-1.5 py-px text-[9.5px] text-ok">
                                当前
                              </span>
                            ) : null}
                          </span>
                          {entry.message ? (
                            <span className="mt-0.5 block truncate text-[11px] font-normal text-ink-3">
                              {entry.message}
                            </span>
                          ) : null}
                        </span>
                      </DropdownMenu.Item>
                    ))}
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            </div>
          )}

          <div className="flex shrink-0 items-center gap-1">
            <div className="flex items-center rounded-lg border border-hairline bg-card p-0.5">
              <button
                type="button"
                onClick={() => setMode('file')}
                className={cn(
                  'inline-flex h-6 items-center rounded-md px-2 text-[11px] font-medium transition-colors',
                  mode === 'file' ? 'bg-active text-ink' : 'text-ink-3 hover:text-ink-2',
                )}
              >
                内容
              </button>
              <button
                type="button"
                onClick={() => setMode('diff')}
                className={cn(
                  'inline-flex h-6 items-center rounded-md px-2 text-[11px] font-medium transition-colors',
                  mode === 'diff' ? 'bg-active text-ink' : 'text-ink-3 hover:text-ink-2',
                )}
              >
                差异
              </button>
            </div>
          </div>
        </div>

        {/* Viewer body */}
        {mode === 'file' ? (
          <div className="min-h-0 flex-1 overflow-hidden bg-code">
            {selectedPath && selectedIsBinary ? (
              <div className="flex h-full items-center justify-center overflow-auto px-6 py-8">
                <div className="flex w-full max-w-[340px] flex-col items-center rounded-2xl border border-hairline bg-card/70 px-6 py-7 text-center shadow-[0_18px_44px_-28px_rgba(0,0,0,0.7)]">
                  <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-hairline bg-card-2 text-warn/85">
                    {/\.(png|jpe?g|webp|gif|bmp|ico)$/i.test(selectedPath) ? (
                      <ImageIcon size={20} />
                    ) : (
                      <Box size={20} />
                    )}
                  </span>
                  <div className="mt-3.5 w-full break-words text-[13px] font-medium text-ink">
                    {selectedPath.split('/').pop()}
                  </div>
                  <div className="mt-1 w-full break-all font-mono text-[10.5px] text-ink-3">{selectedPath}</div>
                  <div className="mt-4 grid w-full grid-cols-2 gap-2">
                    <div className="rounded-xl border border-hairline bg-canvas/50 px-2.5 py-2 text-left">
                      <div className="text-[10px] font-medium uppercase tracking-wider text-ink-3">类型</div>
                      <div className="mt-0.5 truncate text-[11.5px] text-ink">{binaryTypeLabel(selectedPath)}</div>
                    </div>
                    <div className="rounded-xl border border-hairline bg-canvas/50 px-2.5 py-2 text-left">
                      <div className="text-[10px] font-medium uppercase tracking-wider text-ink-3">大小</div>
                      <div className="mt-0.5 font-mono text-[11.5px] tabular-nums text-ink">
                        {formatBytes(fileSize)}
                      </div>
                    </div>
                  </div>
                  <p className="mt-4 text-[11px] leading-relaxed text-ink-3">
                    这是二进制资源文件，无法以文本方式预览。可在 3D 舞台、构建日志或本地工程目录中查看与使用。
                  </p>
                </div>
              </div>
            ) : fileLoading && !content ? (
              <div className="space-y-2.5 p-4">
                {[72, 54, 84, 40, 66, 58, 78, 48].map((width, i) => (
                  <div key={i} className="flex items-center gap-3">
                    <div className="skeleton h-2 w-5 shrink-0 rounded" />
                    <div className="skeleton h-2.5 rounded" style={{ width: `${width}%` }} />
                  </div>
                ))}
              </div>
            ) : fileError ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
                <X size={18} className="text-danger" />
                <div className="text-[12px] text-ink">读取文件失败</div>
                <div className="max-w-[300px] break-words text-[11px] leading-relaxed text-ink-3">{fileError}</div>
                {selectedPath ? (
                  <button
                    type="button"
                    onClick={() => void loadFile(selectedPath)}
                    className="mt-1 inline-flex h-7 items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 text-[11.5px] text-ink hover:bg-card-2"
                  >
                    <RefreshCw size={12} />
                    重试
                  </button>
                ) : null}
              </div>
            ) : !selectedPath ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center text-ink-3">
                <FileCode2 size={20} />
                <span className="text-[12px]">从左侧选择一个文件查看内容</span>
              </div>
            ) : (
              <CodeBlock
                code={content}
                language={languageForPath(selectedPath)}
                className="h-full rounded-none border-0 bg-code"
                bodyClassName="min-h-0 flex-1 overflow-auto"
              >
                <div className="w-max min-w-full py-3 pr-8 font-mono text-[12px] leading-[1.7]">
                  {codeLines.map((line, index) => (
                    <div key={index} className="flex hover:bg-hover/60">
                      <span className="sticky left-0 z-10 w-11 shrink-0 select-none bg-code pr-3 text-right text-[11px] tabular-nums text-ink-3/65">
                        {index + 1}
                      </span>
                      <span className="whitespace-pre pl-1 pr-2 text-ink/90">
                        {highlightLine(line, selectedPath) || ' '}
                      </span>
                    </div>
                  ))}
                  {fileLoading ? (
                    <div className="flex items-center gap-2 px-4 pt-2 text-[11px] text-ink-3">
                      <TextDotsLoader size="sm" text="正在刷新" />
                    </div>
                  ) : null}
                </div>
              </CodeBlock>
            )}
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto bg-code">
            {diffLoading ? (
              <div className="space-y-2.5 p-4">
                {[64, 48, 76, 58, 38, 70].map((width, i) => (
                  <div key={i} className="skeleton h-2.5 rounded" style={{ width: `${width}%` }} />
                ))}
              </div>
            ) : diffError ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
                <X size={18} className="text-danger" />
                <div className="text-[12px] text-ink">读取版本差异失败</div>
                <div className="max-w-[300px] break-words text-[11px] leading-relaxed text-ink-3">{diffError}</div>
              </div>
            ) : versions.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center text-ink-3">
                <FileDiff size={20} />
                <span className="text-[12px]">暂无 Git 版本记录</span>
              </div>
            ) : diffLines.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center text-ink-3">
                <FileDiff size={20} />
                <span className="text-[12px]">该版本没有可显示的差异</span>
              </div>
            ) : (
              <div className="min-w-max py-2 font-mono text-[11.5px] leading-[1.7]">
                {diffLines.map((line, index) => {
                  const rowTone =
                    line.kind === 'add'
                      ? 'bg-ok/10 text-ok'
                      : line.kind === 'del'
                        ? 'bg-danger/10 text-danger'
                        : line.kind === 'hunk'
                          ? 'bg-accent/10 text-accent-ink'
                          : line.kind === 'meta'
                            ? 'bg-card/50 text-ink-3'
                            : 'text-ink-2';
                  const sign = line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : line.kind === 'ctx' ? ' ' : '';
                  return (
                    <div key={index} className={cn('flex', rowTone)}>
                      <span className="w-10 shrink-0 select-none pr-2 text-right text-[10.5px] tabular-nums opacity-55">
                        {line.kind === 'ctx' || line.kind === 'del' ? (line.oldNo ?? '') : ''}
                      </span>
                      <span className="w-10 shrink-0 select-none pr-2 text-right text-[10.5px] tabular-nums opacity-55">
                        {line.kind === 'ctx' || line.kind === 'add' ? (line.newNo ?? '') : ''}
                      </span>
                      <span className="w-4 shrink-0 select-none text-center font-medium opacity-80">{sign}</span>
                      <span className="whitespace-pre pl-1 pr-5">{line.text || ' '}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
