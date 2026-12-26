import { useMemo, useState } from 'react';
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  AlertCircle,
  GitFork,
  Loader2,
  Network,
  RefreshCw,
  Search,
  ShieldAlert,
} from 'lucide-react';
import type {
  CodeSymbolItem,
  GraphAnalysisRun,
  GraphEdgeItem,
  GraphNodeItem,
  ImpactAnalysisResponse,
  Repository,
} from '../types/api';

export interface GraphBundleState {
  loading: boolean;
  running: boolean;
  impactLoading: boolean;
  error: string | null;
  impactError: string | null;
  run: GraphAnalysisRun | null;
  nodes: GraphNodeItem[];
  edges: GraphEdgeItem[];
  symbols: CodeSymbolItem[];
  impact: ImpactAnalysisResponse | null;
}

interface CodeIntelligenceGraphPanelProps {
  repository: Repository | null;
  state: GraphBundleState;
  onBuildGraph: (repo: Repository, force?: boolean) => void;
  onAnalyzeImpact: (repo: Repository, target: string) => void;
}

const NODE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  repository: { bg: '#0f172a', border: '#38bdf8', text: '#e0f2fe' },
  directory: { bg: '#1e293b', border: '#64748b', text: '#e2e8f0' },
  file: { bg: '#172554', border: '#60a5fa', text: '#dbeafe' },
  module: { bg: '#1e1b4b', border: '#818cf8', text: '#e0e7ff' },
  class: { bg: '#3b0764', border: '#c084fc', text: '#f3e8ff' },
  database_model: { bg: '#451a03', border: '#f59e0b', text: '#fef3c7' },
  function: { bg: '#064e3b', border: '#34d399', text: '#d1fae5' },
  method: { bg: '#065f46', border: '#6ee7b7', text: '#d1fae5' },
  api_endpoint: { bg: '#4c0519', border: '#fb7185', text: '#ffe4e6' },
  external_dependency: { bg: '#1f2937', border: '#9ca3af', text: '#f3f4f6' },
};

const RELATIONSHIP_OPTIONS = [
  'ALL',
  'CONTAINS',
  'DEFINES',
  'IMPORTS',
  'CALLS',
  'INHERITS',
  'EXPOSES',
  'USES',
  'DEPENDS_ON',
  'RELATES_TO',
];

const NODE_TYPE_OPTIONS = [
  'ALL',
  'repository',
  'directory',
  'file',
  'module',
  'class',
  'function',
  'method',
  'api_endpoint',
  'database_model',
  'external_dependency',
];

export function CodeIntelligenceGraphPanel({
  repository,
  state,
  onBuildGraph,
  onAnalyzeImpact,
}: CodeIntelligenceGraphPanelProps) {
  const [activeTab, setActiveTab] = useState<'graph' | 'impact' | 'symbols'>('graph');
  const [nodeTypeFilter, setNodeTypeFilter] = useState('ALL');
  const [relTypeFilter, setRelTypeFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedNodeKey, setSelectedNodeKey] = useState<string | null>(null);
  const [impactTarget, setImpactTarget] = useState('');

  const filteredNodes = useMemo(() => {
    const needle = searchQuery.trim().toLowerCase();
    return state.nodes.filter((n) => {
      if (nodeTypeFilter !== 'ALL' && n.node_type !== nodeTypeFilter) {
        return false;
      }
      if (!needle) return true;
      return (
        n.label.toLowerCase().includes(needle) ||
        (n.qualified_name?.toLowerCase().includes(needle) ?? false) ||
        (n.file_path?.toLowerCase().includes(needle) ?? false)
      );
    });
  }, [state.nodes, nodeTypeFilter, searchQuery]);

  const filteredEdges = useMemo(() => {
    const visibleKeys = new Set(filteredNodes.map((n) => n.node_key));
    return state.edges.filter((e) => {
      if (relTypeFilter !== 'ALL' && e.relationship_type !== relTypeFilter) {
        return false;
      }
      return visibleKeys.has(e.source_node_key) && visibleKeys.has(e.target_node_key);
    });
  }, [state.edges, filteredNodes, relTypeFilter]);

  const flowNodes = useMemo<Node[]>(() => {
    // Deterministic layered grid layout grouped by node type for readability without external layout deps.
    const groups = new Map<string, GraphNodeItem[]>();
    for (const item of filteredNodes.slice(0, 120)) {
      const list = groups.get(item.node_type) ?? [];
      list.push(item);
      groups.set(item.node_type, list);
    }

    const orderedTypes = [
      'repository',
      'directory',
      'file',
      'module',
      'api_endpoint',
      'database_model',
      'class',
      'function',
      'method',
      'external_dependency',
    ];

    const nodes: Node[] = [];
    let rowY = 20;
    for (const nType of orderedTypes) {
      const items = groups.get(nType);
      if (!items || items.length === 0) continue;
      const palette = NODE_COLORS[nType] ?? NODE_COLORS.file;
      const cols = Math.min(items.length, 6);
      items.forEach((item, idx) => {
        const col = idx % cols;
        const subRow = Math.floor(idx / cols);
        const isSelected = selectedNodeKey === item.node_key;
        nodes.push({
          id: item.node_key,
          position: { x: 24 + col * 220, y: rowY + subRow * 78 },
          data: {
            label: `${item.label} (${item.node_type.replace('_', ' ')})`,
          },
          style: {
            background: palette.bg,
            color: palette.text,
            border: `${isSelected ? 2 : 1}px solid ${isSelected ? '#38bdf8' : palette.border}`,
            borderRadius: 10,
            padding: '8px 10px',
            fontSize: 12,
            width: 195,
          },
        });
      });
      const subRows = Math.ceil(items.length / cols);
      rowY += subRows * 78 + 38;
    }
    return nodes;
  }, [filteredNodes, selectedNodeKey]);

  const flowEdges = useMemo<Edge[]>(() => {
    const includedIds = new Set(flowNodes.map((n) => n.id));
    return filteredEdges
      .filter((e) => includedIds.has(e.source_node_key) && includedIds.has(e.target_node_key))
      .slice(0, 250)
      .map((e) => ({
        id: e.id,
        source: e.source_node_key,
        target: e.target_node_key,
        label: e.relationship_type,
        animated: e.relationship_type === 'CALLS' || e.relationship_type === 'EXPOSES',
        style: {
          stroke:
            e.confidence === 'detected'
              ? '#38bdf8'
              : e.confidence === 'inferred'
                ? '#f59e0b'
                : '#64748b',
        },
        labelStyle: { fill: '#cbd5e1', fontSize: 10 },
      }));
  }, [filteredEdges, flowNodes]);

  const selectedNode = useMemo(
    () => state.nodes.find((n) => n.node_key === selectedNodeKey) ?? null,
    [state.nodes, selectedNodeKey]
  );

  const selectedConnections = useMemo(() => {
    if (!selectedNodeKey) return [];
    return state.edges.filter(
      (e) => e.source_node_key === selectedNodeKey || e.target_node_key === selectedNodeKey
    );
  }, [state.edges, selectedNodeKey]);

  const filteredSymbols = useMemo(() => {
    const needle = searchQuery.trim().toLowerCase();
    if (!needle) return state.symbols.slice(0, 100);
    return state.symbols
      .filter(
        (s) =>
          s.name.toLowerCase().includes(needle) ||
          s.qualified_name.toLowerCase().includes(needle) ||
          s.file_path.toLowerCase().includes(needle)
      )
      .slice(0, 100);
  }, [state.symbols, searchQuery]);

  if (!repository) {
    return (
      <section className="rounded-2xl border border-borderSubtle bg-surface/70 p-6">
        <div className="flex items-center gap-3">
          <Network className="h-5 w-5 text-sky-400" />
          <h2 className="text-base font-semibold text-slate-100">Code Intelligence Graph</h2>
        </div>
        <p className="mt-2 text-sm text-slate-400">
          Select and analyze a repository to inspect its dependency graph, symbols, and change impact.
        </p>
      </section>
    );
  }

  return (
    <section
      aria-label="Code Intelligence Graph"
      className="rounded-2xl border border-borderSubtle bg-surface/70 p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-sky-500/30 bg-sky-500/10 text-sky-300">
            <Network className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-100">Code Intelligence Graph</h2>
            <p className="text-xs text-slate-400">
              {repository.owner}/{repository.name} · Static dependency graph & impact analysis
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={state.running}
            onClick={() => onBuildGraph(repository, false)}
            className="inline-flex items-center gap-2 rounded-lg bg-sky-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {state.running ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            {state.run ? 'Update Graph' : 'Build Graph'}
          </button>
          {state.run && (
            <button
              type="button"
              disabled={state.running}
              onClick={() => onBuildGraph(repository, true)}
              className="rounded-lg border border-borderSubtle bg-canvas/70 px-3 py-2 text-xs font-medium text-slate-200 hover:border-sky-500/50 disabled:opacity-60"
            >
              Force Rebuild
            </button>
          )}
        </div>
      </div>

      {state.error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{state.error}</span>
        </div>
      )}

      {state.run && (
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div className="rounded-xl border border-borderSubtle bg-canvas/60 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-400">Status</div>
            <div className="mt-1 text-sm font-semibold text-sky-300">{state.run.status}</div>
          </div>
          <div className="rounded-xl border border-borderSubtle bg-canvas/60 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-400">Nodes</div>
            <div className="mt-1 text-sm font-semibold text-slate-100">{state.run.node_count}</div>
          </div>
          <div className="rounded-xl border border-borderSubtle bg-canvas/60 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-400">Edges</div>
            <div className="mt-1 text-sm font-semibold text-slate-100">{state.run.edge_count}</div>
          </div>
          <div className="rounded-xl border border-borderSubtle bg-canvas/60 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-400">Symbols</div>
            <div className="mt-1 text-sm font-semibold text-slate-100">{state.run.symbol_count}</div>
          </div>
          <div className="rounded-xl border border-borderSubtle bg-canvas/60 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-400">Reused Files</div>
            <div className="mt-1 text-sm font-semibold text-emerald-300">
              {state.run.reused_files_count}
            </div>
          </div>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-3">
        <div className="flex gap-2">
          {(['graph', 'impact', 'symbols'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setActiveTab(tab)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activeTab === tab
                  ? 'bg-sky-500/20 text-sky-200 ring-1 ring-sky-500/40'
                  : 'text-slate-400 hover:bg-canvas/70 hover:text-slate-200'
              }`}
            >
              {tab === 'graph' ? 'Interactive Graph' : tab === 'impact' ? 'Impact Analysis' : 'Symbols'}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search nodes or symbols..."
              aria-label="Search graph nodes or symbols"
              className="rounded-lg border border-borderSubtle bg-canvas/80 py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          {activeTab === 'graph' && (
            <>
              <select
                aria-label="Filter by node type"
                value={nodeTypeFilter}
                onChange={(e) => setNodeTypeFilter(e.target.value)}
                className="rounded-lg border border-borderSubtle bg-canvas/80 px-2.5 py-1.5 text-xs text-slate-200"
              >
                {NODE_TYPE_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt === 'ALL' ? 'All node types' : opt}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by relationship type"
                value={relTypeFilter}
                onChange={(e) => setRelTypeFilter(e.target.value)}
                className="rounded-lg border border-borderSubtle bg-canvas/80 px-2.5 py-1.5 text-xs text-slate-200"
              >
                {RELATIONSHIP_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt === 'ALL' ? 'All relationships' : opt}
                  </option>
                ))}
              </select>
            </>
          )}
        </div>
      </div>

      {state.loading ? (
        <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
          Loading dependency graph...
        </div>
      ) : activeTab === 'graph' ? (
        state.nodes.length === 0 ? (
          <div className="py-10 text-center text-sm text-slate-400">
            No dependency graph has been built yet. Click <span className="text-slate-200">Build Graph</span> to extract symbols and relationships.
          </div>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="h-[440px] overflow-hidden rounded-xl border border-borderSubtle bg-slate-950 lg:col-span-8">
              <ReactFlow
                nodes={flowNodes}
                edges={flowEdges}
                fitView
                onNodeClick={(_event, node) => {
                  setSelectedNodeKey(node.id);
                  setImpactTarget(node.id);
                }}
              >
                <Background gap={18} size={1} color="#1e293b" />
                <Controls />
                <MiniMap
                  nodeColor={(n) => {
                    const item = state.nodes.find((x) => x.node_key === n.id);
                    return NODE_COLORS[item?.node_type ?? 'file']?.border ?? '#38bdf8';
                  }}
                />
              </ReactFlow>
            </div>

            <div className="rounded-xl border border-borderSubtle bg-canvas/70 p-4 lg:col-span-4">
              <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-300">
                <GitFork className="h-3.5 w-3.5 text-sky-400" />
                Node Details
              </h3>
              {!selectedNode ? (
                <p className="mt-3 text-xs text-slate-400">
                  Click any node in the graph to inspect its source file, line range, and static relationships.
                </p>
              ) : (
                <div className="mt-3 space-y-2 text-xs">
                  <div>
                    <span className="text-slate-400">Name:</span>{' '}
                    <span className="font-medium text-slate-100">{selectedNode.label}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Type:</span>{' '}
                    <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-200">
                      {selectedNode.node_type}
                    </span>
                  </div>
                  {selectedNode.file_path && (
                    <div>
                      <span className="text-slate-400">File:</span>{' '}
                      <code className="break-all text-slate-200">{selectedNode.file_path}</code>
                    </div>
                  )}
                  {selectedNode.line_start != null && (
                    <div>
                      <span className="text-slate-400">Lines:</span>{' '}
                      <span className="text-slate-200">
                        L{selectedNode.line_start}
                        {selectedNode.line_end && selectedNode.line_end !== selectedNode.line_start
                          ? `–L${selectedNode.line_end}`
                          : ''}
                      </span>
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      const target = selectedNode.file_path || selectedNode.node_key;
                      setImpactTarget(target);
                      setActiveTab('impact');
                      onAnalyzeImpact(repository, target);
                    }}
                    className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] font-medium text-amber-200 hover:bg-amber-500/20"
                  >
                    <ShieldAlert className="h-3.5 w-3.5" />
                    Check Impact
                  </button>
                  <div className="border-t border-borderSubtle pt-2">
                    <div className="mb-1.5 text-[11px] font-semibold text-slate-400">
                      Connections ({selectedConnections.length})
                    </div>
                    <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                      {selectedConnections.slice(0, 25).map((edge) => (
                        <li
                          key={edge.id}
                          className="rounded-lg border border-borderSubtle/70 bg-surface/60 p-2 text-[11px]"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-sky-300">
                              {edge.relationship_type}
                            </span>
                            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                              {edge.confidence}
                            </span>
                          </div>
                          <div className="mt-1 break-all text-slate-300">
                            {edge.source_node_key === selectedNodeKey
                              ? `→ ${edge.target_node_key}`
                              : `← ${edge.source_node_key}`}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </div>
          </div>
        )
      ) : activeTab === 'impact' ? (
        <div className="mt-4 space-y-4">
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (impactTarget.trim()) {
                onAnalyzeImpact(repository, impactTarget.trim());
              }
            }}
          >
            <input
              type="text"
              value={impactTarget}
              onChange={(e) => setImpactTarget(e.target.value)}
              placeholder="Enter file path, symbol name, or node key..."
              aria-label="Impact analysis target"
              className="min-w-[260px] flex-1 rounded-lg border border-borderSubtle bg-canvas/80 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={state.impactLoading || !impactTarget.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-amber-500 disabled:opacity-60"
            >
              {state.impactLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <ShieldAlert className="h-3.5 w-3.5" />
              )}
              Analyze Impact
            </button>
          </form>

          {state.impactError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
              {state.impactError}
            </div>
          )}

          {state.impact && (
            <div className="space-y-3">
              <p className="text-xs text-amber-200/90">{state.impact.disclaimer}</p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-borderSubtle bg-canvas/60 p-3 text-xs">
                  <div className="text-slate-400">Direct Impacts</div>
                  <div className="mt-1 text-base font-semibold text-amber-300">
                    {state.impact.direct_impacts.length}
                  </div>
                </div>
                <div className="rounded-lg border border-borderSubtle bg-canvas/60 p-3 text-xs">
                  <div className="text-slate-400">Transitive Impacts</div>
                  <div className="mt-1 text-base font-semibold text-sky-300">
                    {state.impact.transitive_impacts.length}
                  </div>
                </div>
                <div className="rounded-lg border border-borderSubtle bg-canvas/60 p-3 text-xs">
                  <div className="text-slate-400">Affected Endpoints</div>
                  <div className="mt-1 text-base font-semibold text-rose-300">
                    {state.impact.affected_endpoints.length}
                  </div>
                </div>
                <div className="rounded-lg border border-borderSubtle bg-canvas/60 p-3 text-xs">
                  <div className="text-slate-400">Affected Models</div>
                  <div className="mt-1 text-base font-semibold text-purple-300">
                    {state.impact.affected_models.length}
                  </div>
                </div>
              </div>

              {[...state.impact.direct_impacts, ...state.impact.transitive_impacts].length === 0 ? (
                <p className="text-xs text-slate-400">
                  No static dependents found for <code className="text-slate-200">{state.impact.target_query}</code>.
                </p>
              ) : (
                <ul className="space-y-2">
                  {[...state.impact.direct_impacts, ...state.impact.transitive_impacts].map(
                    (item) => (
                      <li
                        key={item.node_key}
                        className="rounded-lg border border-borderSubtle bg-canvas/60 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-slate-100">
                            {item.label}{' '}
                            <span className="text-slate-400">({item.node_type})</span>
                          </span>
                          <div className="flex items-center gap-1.5">
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-200">
                              {item.impact_kind} (d={item.distance})
                            </span>
                            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                              {item.confidence}
                            </span>
                          </div>
                        </div>
                        {item.file_path && (
                          <div className="mt-1 text-[11px] text-slate-400">{item.file_path}</div>
                        )}
                        <div className="mt-1 text-[11px] text-slate-300">
                          Path: {item.relationship_path.join(' ')}
                        </div>
                      </li>
                    )
                  )}
                </ul>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="mt-4 overflow-x-auto">
          {filteredSymbols.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-400">
              No symbols match the current filter.
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-borderSubtle text-slate-400">
                  <th className="py-2 pr-3">Symbol</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Language</th>
                  <th className="py-2 pr-3">File</th>
                  <th className="py-2">Lines</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle/50">
                {filteredSymbols.map((sym) => (
                  <tr key={sym.id} className="text-slate-200">
                    <td className="py-2 pr-3 font-medium">{sym.name}</td>
                    <td className="py-2 pr-3">
                      <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[11px] text-sky-200">
                        {sym.symbol_type}
                      </span>
                    </td>
                    <td className="py-2 pr-3 text-slate-400">{sym.language}</td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                      {sym.file_path}
                    </td>
                    <td className="py-2 text-slate-400">
                      L{sym.line_start}–L{sym.line_end}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
