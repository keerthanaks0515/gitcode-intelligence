import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, FileCode2, Folder, FolderOpen, Star } from 'lucide-react';
import type { RepositoryFile } from '../types/api';

interface FileTreeExplorerProps {
  files: RepositoryFile[];
  totalFiles: number;
  totalFolders: number;
}

interface TreeNode {
  name: string;
  path: string;
  isFolder: boolean;
  file?: RepositoryFile;
  children: TreeNode[];
}

function buildTree(items: RepositoryFile[]): TreeNode[] {
  const rootMap = new Map<string, TreeNode>();

  const getOrCreateFolder = (
    map: Map<string, TreeNode>,
    name: string,
    fullPath: string
  ): TreeNode => {
    let node = map.get(name);
    if (!node) {
      node = { name, path: fullPath, isFolder: true, children: [] };
      map.set(name, node);
    }
    return node;
  };

  for (const item of items) {
    const parts = item.path.split('/').filter(Boolean);
    if (parts.length === 0) continue;

    let currentMap = rootMap;
    let currentChildren: TreeNode[] | null = null;

    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const partialPath = parts.slice(0, i + 1).join('/');
      const isLast = i === parts.length - 1;

      if (isLast && item.node_type === 'blob') {
        const fileNode: TreeNode = {
          name: part,
          path: item.path,
          isFolder: false,
          file: item,
          children: [],
        };
        if (currentChildren) {
          currentChildren.push(fileNode);
        } else {
          rootMap.set(`file:${item.path}`, fileNode);
        }
      } else {
        let folderNode: TreeNode | undefined;
        if (currentChildren) {
          folderNode = currentChildren.find((c) => c.isFolder && c.name === part);
          if (!folderNode) {
            folderNode = { name: part, path: partialPath, isFolder: true, children: [] };
            currentChildren.push(folderNode);
          }
        } else {
          folderNode = getOrCreateFolder(currentMap, part, partialPath);
        }
        currentChildren = folderNode.children;
      }
    }
  }

  const sortNodes = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .map((n) => ({ ...n, children: sortNodes(n.children) }))
      .sort((a, b) => {
        if (a.isFolder !== b.isFolder) return a.isFolder ? -1 : 1;
        return a.name.localeCompare(b.name);
      });

  return sortNodes(Array.from(rootMap.values()));
}

function TreeRow({
  node,
  depth,
  expanded,
  onToggle,
}: {
  node: TreeNode;
  depth: number;
  expanded: Set<string>;
  onToggle: (path: string) => void;
}) {
  const isOpen = expanded.has(node.path);

  if (node.isFolder) {
    return (
      <div>
        <button
          type="button"
          onClick={() => onToggle(node.path)}
          style={{ paddingLeft: `${depth * 16 + 8}px` }}
          className="flex w-full items-center gap-1.5 rounded py-1 pr-2 text-left text-xs text-slate-200 transition hover:bg-slate-800/60"
        >
          {isOpen ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          )}
          {isOpen ? (
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-sky-400" />
          ) : (
            <Folder className="h-3.5 w-3.5 shrink-0 text-sky-400" />
          )}
          <span className="font-mono font-medium">{node.name}</span>
        </button>
        {isOpen &&
          node.children.map((child) => (
            <TreeRow
              key={child.path}
              node={child}
              depth={depth + 1}
              expanded={expanded}
              onToggle={onToggle}
            />
          ))}
      </div>
    );
  }

  return (
    <div
      style={{ paddingLeft: `${depth * 16 + 26}px` }}
      className="flex items-center justify-between gap-2 rounded py-1 pr-2 text-xs text-slate-300 hover:bg-slate-800/40"
    >
      <div className="flex min-w-0 items-center gap-1.5">
        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-slate-400" />
        <span className="truncate font-mono">{node.name}</span>
        {node.file?.is_important && (
          <Star className="h-3 w-3 shrink-0 text-amber-400" aria-label="Important file" />
        )}
      </div>
      <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
        {node.file?.category}
      </span>
    </div>
  );
}

export function FileTreeExplorer({
  files,
  totalFiles,
  totalFolders,
}: FileTreeExplorerProps) {
  const tree = useMemo(() => buildTree(files), [files]);
  const [expanded, setExpanded] = useState<Set<string>>(() => {
    const initial = new Set<string>();
    for (const node of tree) {
      if (node.isFolder) initial.add(node.path);
    }
    return initial;
  });

  const extensionSummary = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of files) {
      if (item.node_type === 'blob' && item.extension) {
        counts.set(item.extension, (counts.get(item.extension) ?? 0) + 1);
      }
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 12);
  }, [files]);

  const importantFiles = useMemo(
    () => files.filter((f) => f.node_type === 'blob' && f.is_important).slice(0, 15),
    [files]
  );

  function toggleFolder(path: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
        <span className="rounded-md border border-slate-700 bg-slate-900/70 px-2.5 py-1">
          Files: <strong className="text-slate-100">{totalFiles}</strong>
        </span>
        <span className="rounded-md border border-slate-700 bg-slate-900/70 px-2.5 py-1">
          Folders: <strong className="text-slate-100">{totalFolders}</strong>
        </span>
        {extensionSummary.map(([ext, count]) => (
          <span
            key={ext}
            className="rounded-md border border-slate-800 bg-slate-900/50 px-2 py-1 font-mono text-[11px] text-slate-400"
          >
            {ext}: {count}
          </span>
        ))}
      </div>

      {importantFiles.length > 0 && (
        <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/40 p-3">
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Important Files
          </h4>
          <div className="flex flex-wrap gap-1.5">
            {importantFiles.map((f) => (
              <span
                key={f.id}
                className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-200"
              >
                {f.path}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="max-h-80 overflow-y-auto rounded-lg border border-borderSubtle/80 bg-slate-950/60 p-2">
        {tree.length === 0 ? (
          <p className="p-4 text-center text-xs text-slate-400">
            No non-excluded files found in repository tree.
          </p>
        ) : (
          tree.map((node) => (
            <TreeRow
              key={node.path}
              node={node}
              depth={0}
              expanded={expanded}
              onToggle={toggleFolder}
            />
          ))
        )}
      </div>
    </div>
  );
}
