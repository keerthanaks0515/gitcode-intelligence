import { useMemo, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  BookOpen,
  Cpu,
  ExternalLink,
  FileText,
  FolderTree,
  GitBranch,
  GitFork,
  Layers,
  Loader2,
  Package,
  Play,
  RefreshCw,
  Search,
  Star,
} from 'lucide-react';
import type {
  Repository,
  RepositoryAnalysis,
  RepositoryDependency,
  RepositoryFile,
  RepositoryInsight,
  RepositoryLanguage,
  RepositoryTechnology,
} from '../types/api';
import { FileTreeExplorer } from './FileTreeExplorer';
import { StatusBadge, type BadgeTone } from './StatusBadge';

export interface AnalysisBundleState {
  loading: boolean;
  running: boolean;
  error: string | null;
  analysis: RepositoryAnalysis | null;
  files: RepositoryFile[];
  languages: RepositoryLanguage[];
  technologies: RepositoryTechnology[];
  dependencies: RepositoryDependency[];
  insights: RepositoryInsight[];
}

interface AnalysisWorkspaceProps {
  repository: Repository | null;
  state: AnalysisBundleState;
  onRunAnalysis: (repository: Repository, force?: boolean) => void;
}

type TabKey = 'overview' | 'languages' | 'technologies' | 'files' | 'dependencies' | 'report';

const LANG_COLORS = [
  'bg-sky-500',
  'bg-indigo-500',
  'bg-emerald-500',
  'bg-amber-500',
  'bg-rose-500',
  'bg-violet-500',
  'bg-cyan-500',
];

function statusTone(status: string | undefined): BadgeTone {
  switch (status) {
    case 'completed':
      return 'success';
    case 'partially_completed':
      return 'warning';
    case 'running':
    case 'pending':
      return 'info';
    case 'failed':
      return 'danger';
    default:
      return 'neutral';
  }
}

function formatDate(iso: string | null): string {
  if (!iso) return 'Not available';
  try {
    return new Date(iso).toLocaleDateString([], {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function AnalysisWorkspace({
  repository,
  state,
  onRunAnalysis,
}: AnalysisWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [depSearch, setDepSearch] = useState('');
  const [depEcosystem, setDepEcosystem] = useState('all');

  const ecosystems = useMemo(() => {
    const set = new Set<string>();
    for (const d of state.dependencies) set.add(d.ecosystem);
    return Array.from(set).sort();
  }, [state.dependencies]);

  const filteredDependencies = useMemo(() => {
    const q = depSearch.trim().toLowerCase();
    return state.dependencies.filter((dep) => {
      if (depEcosystem !== 'all' && dep.ecosystem !== depEcosystem) return false;
      if (!q) return true;
      return (
        dep.name.toLowerCase().includes(q) ||
        dep.source_manifest.toLowerCase().includes(q)
      );
    });
  }, [state.dependencies, depSearch, depEcosystem]);

  const techByCategory = useMemo(() => {
    const grouped = new Map<string, RepositoryTechnology[]>();
    for (const tech of state.technologies) {
      const list = grouped.get(tech.category) ?? [];
      list.push(tech);
      grouped.set(tech.category, list);
    }
    return Array.from(grouped.entries());
  }, [state.technologies]);

  if (!repository) {
    return (
      <section
        aria-label="Repository Intelligence Workspace"
        className="rounded-xl border border-dashed border-slate-700 bg-surface/60 p-8 text-center"
      >
        <Cpu className="mx-auto h-10 w-10 text-slate-500" />
        <h2 className="mt-3 text-base font-semibold text-slate-200">
          Repository Intelligence Engine
        </h2>
        <p className="mx-auto mt-1 max-w-md text-xs text-slate-400">
          Select <strong className="text-slate-200">Analyze</strong> on any registered
          repository above to inspect its languages, technologies, file tree, dependencies,
          and architecture summary.
        </p>
      </section>
    );
  }

  const analysis = state.analysis;

  return (
    <section
      aria-labelledby="analysis-workspace-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2
              id="analysis-workspace-heading"
              className="text-base font-semibold text-slate-100"
            >
              Intelligence Report: {repository.owner}/{repository.name}
            </h2>
            <StatusBadge tone={statusTone(analysis?.status)}>
              {state.running
                ? 'running'
                : analysis?.status ?? 'not_started'}
            </StatusBadge>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Evidence-based analysis stored in PostgreSQL (no repository code executed).
          </p>
        </div>

        <div className="flex items-center gap-2">
          {!analysis ? (
            <button
              type="button"
              disabled={state.running || state.loading}
              onClick={() => onRunAnalysis(repository, false)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-500 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {state.running ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Analyzing...
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" />
                  Run Analysis
                </>
              )}
            </button>
          ) : (
            <button
              type="button"
              disabled={state.running || state.loading}
              onClick={() => onRunAnalysis(repository, true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-sky-500/60 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${state.running ? 'animate-spin' : ''}`} />
              {state.running ? 'Re-analyzing...' : 'Re-analyze'}
            </button>
          )}
        </div>
      </div>

      {/* Loading State */}
      {(state.loading || state.running) && (
        <div
          role="status"
          className="mt-4 flex items-center gap-3 rounded-lg border border-sky-500/30 bg-sky-500/10 p-4 text-xs text-sky-200"
        >
          <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
          <span>
            {state.running
              ? 'Connecting to GitHub REST API, analyzing file tree, manifests, README, and source structure...'
              : 'Loading stored analysis from PostgreSQL...'}
          </span>
        </div>
      )}

      {/* Error State */}
      {!state.loading && !state.running && state.error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <div>
            <p className="font-semibold">Analysis Error</p>
            <p className="mt-0.5">{state.error}</p>
          </div>
        </div>
      )}

      {/* Empty State */}
      {!state.loading && !state.running && !state.error && !analysis && (
        <div className="mt-4 rounded-lg border border-dashed border-slate-700 bg-slate-900/40 p-8 text-center">
          <p className="text-sm font-medium text-slate-200">
            No analysis stored yet for {repository.owner}/{repository.name}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Click <strong>Run Analysis</strong> to fetch GitHub metadata, file tree,
            languages, dependencies, and architecture insights.
          </p>
        </div>
      )}

      {/* Analysis Tabs & Content */}
      {!state.loading && !state.running && analysis && (
        <div className="mt-4 space-y-5">
          {analysis.is_partial && (
            <div className="flex items-start gap-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <span>
                Partial analysis: repository exceeded configured file/tree limits. See the
                Report tab for exact limitations.
              </span>
            </div>
          )}

          <nav aria-label="Analysis sections" className="flex flex-wrap gap-1.5 border-b border-borderSubtle pb-3">
            {(
              [
                ['overview', 'Overview', Layers],
                ['languages', `Languages (${state.languages.length})`, Cpu],
                ['technologies', `Technologies (${state.technologies.length})`, BookOpen],
                ['files', `Files (${analysis.total_files})`, FolderTree],
                ['dependencies', `Dependencies (${state.dependencies.length})`, Package],
                ['report', 'Intelligence Report', FileText],
              ] as const
            ).map(([key, label, Icon]) => (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === key
                    ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                    : 'border border-transparent text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            ))}
          </nav>

          {/* A. Overview */}
          {activeTab === 'overview' && (
            <div className="space-y-4">
              <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <a
                      href={repository.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 text-sm font-semibold text-sky-300 hover:text-sky-200"
                    >
                      {repository.owner}/{repository.name}
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                    <p className="mt-1 text-sm text-slate-300">
                      {analysis.description ?? 'Not available'}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200">
                      <Star className="h-3.5 w-3.5 text-amber-400" />
                      {analysis.stars.toLocaleString()}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200">
                      <GitFork className="h-3.5 w-3.5 text-sky-400" />
                      {analysis.forks.toLocaleString()}
                    </span>
                  </div>
                </div>

                <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-borderSubtle/70 pt-4 text-xs sm:grid-cols-4">
                  <div>
                    <dt className="text-slate-500">Visibility</dt>
                    <dd className="font-medium text-slate-200">
                      {analysis.visibility ?? 'Not available'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Primary Language</dt>
                    <dd className="font-medium text-slate-200">
                      {analysis.primary_language ?? 'Not available'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Default Branch</dt>
                    <dd className="inline-flex items-center gap-1 font-mono font-medium text-slate-200">
                      <GitBranch className="h-3 w-3 text-emerald-400" />
                      {analysis.default_branch ?? 'Not available'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">License</dt>
                    <dd className="font-medium text-slate-200">
                      {analysis.license_name ?? 'Not available'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Watchers</dt>
                    <dd className="font-medium text-slate-200">{analysis.watchers}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Open Issues</dt>
                    <dd className="font-medium text-slate-200">{analysis.open_issues_count}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Created</dt>
                    <dd className="font-medium text-slate-200">
                      {formatDate(analysis.repo_created_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Last Updated</dt>
                    <dd className="font-medium text-slate-200">
                      {formatDate(analysis.repo_updated_at)}
                    </dd>
                  </div>
                </dl>

                {analysis.topics.length > 0 && (
                  <div className="mt-4 flex flex-wrap gap-1.5 border-t border-borderSubtle/70 pt-3">
                    {analysis.topics.map((topic) => (
                      <span
                        key={topic}
                        className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] text-sky-200"
                      >
                        {topic}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* B. Language Analytics */}
          {activeTab === 'languages' && (
            <div className="space-y-4">
              {state.languages.length === 0 ? (
                <p className="text-xs text-slate-400">No programming languages detected.</p>
              ) : (
                <>
                  <div
                    aria-label="Language distribution chart"
                    className="flex h-3 w-full overflow-hidden rounded-full bg-slate-800"
                  >
                    {state.languages.map((lang, idx) => (
                      <div
                        key={lang.id}
                        style={{ width: `${Math.max(lang.percentage, 1)}%` }}
                        className={LANG_COLORS[idx % LANG_COLORS.length]}
                        title={`${lang.name}: ${lang.percentage}%`}
                      />
                    ))}
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-borderSubtle text-slate-400">
                          <th className="pb-2 pr-4 font-medium">Language</th>
                          <th className="pb-2 pr-4 font-medium">Byte Share</th>
                          <th className="pb-2 pr-4 font-medium">Estimated Bytes</th>
                          <th className="pb-2 font-medium">Tree Files</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-borderSubtle/60">
                        {state.languages.map((lang, idx) => (
                          <tr key={lang.id}>
                            <td className="py-2 pr-4 font-medium text-slate-100">
                              <span className="inline-flex items-center gap-2">
                                <span
                                  className={`h-2.5 w-2.5 rounded-full ${
                                    LANG_COLORS[idx % LANG_COLORS.length]
                                  }`}
                                />
                                {lang.name}
                              </span>
                            </td>
                            <td className="py-2 pr-4 font-mono text-slate-200">
                              {lang.percentage.toFixed(2)}%
                            </td>
                            <td className="py-2 pr-4 font-mono text-slate-400">
                              {lang.bytes_count.toLocaleString()}
                            </td>
                            <td className="py-2 font-mono text-slate-300">{lang.file_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          )}

          {/* C. Technology Stack */}
          {activeTab === 'technologies' && (
            <div className="space-y-4">
              {techByCategory.length === 0 ? (
                <p className="text-xs text-slate-400">
                  No frameworks or technologies detected from supported manifests.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  {techByCategory.map(([category, items]) => (
                    <div
                      key={category}
                      className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4"
                    >
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        {category}
                      </h4>
                      <ul className="mt-2.5 space-y-2">
                        {items.map((tech) => (
                          <li
                            key={tech.id}
                            className="flex items-start justify-between gap-2 text-xs"
                          >
                            <div>
                              <span className="font-medium text-slate-100">{tech.name}</span>
                              <p className="font-mono text-[11px] text-slate-400">
                                {tech.evidence_file} ({tech.detection_method})
                              </p>
                            </div>
                            <StatusBadge
                              tone={tech.confidence === 'high' ? 'success' : 'info'}
                            >
                              {tech.confidence}
                            </StatusBadge>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* D. File Explorer */}
          {activeTab === 'files' && (
            <FileTreeExplorer
              files={state.files}
              totalFiles={analysis.total_files}
              totalFolders={analysis.total_folders}
            />
          )}

          {/* E. Dependency Explorer */}
          {activeTab === 'dependencies' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                <div className="relative flex-1 min-w-[200px]">
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-500" />
                  <input
                    type="text"
                    value={depSearch}
                    onChange={(e) => setDepSearch(e.target.value)}
                    placeholder="Search dependencies or manifest..."
                    aria-label="Search dependencies"
                    className="w-full rounded-lg border border-slate-700 bg-slate-900/80 py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder-slate-500 outline-none focus:border-sky-500"
                  />
                </div>
                <select
                  value={depEcosystem}
                  onChange={(e) => setDepEcosystem(e.target.value)}
                  aria-label="Filter by ecosystem"
                  className="rounded-lg border border-slate-700 bg-slate-900/80 px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-sky-500"
                >
                  <option value="all">All ecosystems</option>
                  {ecosystems.map((eco) => (
                    <option key={eco} value={eco}>
                      {eco}
                    </option>
                  ))}
                </select>
              </div>

              {filteredDependencies.length === 0 ? (
                <p className="rounded-lg border border-dashed border-slate-700 p-6 text-center text-xs text-slate-400">
                  No dependencies match the current filter.
                </p>
              ) : (
                <div className="max-h-80 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-borderSubtle text-slate-400">
                        <th className="pb-2 pr-4 font-medium">Package</th>
                        <th className="pb-2 pr-4 font-medium">Version</th>
                        <th className="pb-2 pr-4 font-medium">Scope</th>
                        <th className="pb-2 pr-4 font-medium">Ecosystem</th>
                        <th className="pb-2 font-medium">Manifest</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-borderSubtle/60">
                      {filteredDependencies.map((dep) => (
                        <tr key={dep.id}>
                          <td className="py-2 pr-4 font-mono font-medium text-slate-100">
                            {dep.name}
                          </td>
                          <td className="py-2 pr-4 font-mono text-slate-300">
                            {dep.version_requirement ?? 'unspecified'}
                          </td>
                          <td className="py-2 pr-4 text-slate-300">{dep.scope}</td>
                          <td className="py-2 pr-4">
                            <StatusBadge tone="neutral">{dep.ecosystem}</StatusBadge>
                          </td>
                          <td className="py-2 font-mono text-slate-400">
                            {dep.source_manifest}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* F. Project Intelligence Report */}
          {activeTab === 'report' && (
            <div className="space-y-4 text-xs">
              <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4">
                <h4 className="font-semibold uppercase tracking-wider text-slate-400">
                  Project Purpose &amp; README Summary
                </h4>
                <p className="mt-2 text-sm text-slate-200">
                  {analysis.architecture_summary?.project_overview ??
                    analysis.readme_summary?.project_purpose ??
                    'Not available'}
                </p>
                {analysis.readme_summary?.problem_statement && (
                  <p className="mt-2 text-slate-300">
                    <strong>Problem Statement:</strong>{' '}
                    {analysis.readme_summary.problem_statement}
                  </p>
                )}
                {analysis.readme_summary &&
                  analysis.readme_summary.main_features.length > 0 && (
                    <ul className="mt-3 list-disc space-y-1 pl-5 text-slate-300">
                      {analysis.readme_summary.main_features.map((feat, idx) => (
                        <li key={idx}>{feat}</li>
                      ))}
                    </ul>
                  )}
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-4">
                  <h4 className="font-semibold uppercase tracking-wider text-emerald-300">
                    Detected Facts (Evidence-Based)
                  </h4>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-300">
                    {(analysis.architecture_summary?.detected_facts ?? []).map(
                      (fact, i) => (
                        <li key={i}>{fact}</li>
                      )
                    )}
                  </ul>
                </div>

                <div className="rounded-lg border border-sky-500/20 bg-sky-500/5 p-4">
                  <h4 className="font-semibold uppercase tracking-wider text-sky-300">
                    Inferred Observations
                  </h4>
                  {(analysis.architecture_summary?.inferred_observations ?? []).length === 0 ? (
                    <p className="mt-2 text-slate-400">None recorded.</p>
                  ) : (
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-300">
                      {(analysis.architecture_summary?.inferred_observations ?? []).map(
                        (obs, i) => (
                          <li key={i}>{obs}</li>
                        )
                      )}
                    </ul>
                  )}
                </div>
              </div>

              {state.insights.length > 0 && (
                <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4">
                  <h4 className="font-semibold uppercase tracking-wider text-slate-400">
                    Source-Code Structural Findings ({state.insights.length} files inspected)
                  </h4>
                  <div className="mt-3 space-y-2.5">
                    {state.insights.slice(0, 10).map((ins) => (
                      <div
                        key={ins.id}
                        className="rounded border border-borderSubtle/70 bg-slate-950/60 p-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-medium text-sky-300">
                            {ins.file_path}
                          </span>
                          <StatusBadge tone="neutral">{ins.language}</StatusBadge>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-400">
                          Classes: {ins.classes.length} · Functions: {ins.functions.length} ·
                          Methods: {ins.methods.length} · Imports: {ins.imports.length}
                          {ins.entry_points.length > 0
                            ? ` · Entry points: ${ins.entry_points.join(', ')}`
                            : ''}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {analysis.limitations.length > 0 && (
                <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-4">
                  <h4 className="font-semibold uppercase tracking-wider text-amber-300">
                    Analysis Limitations
                  </h4>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-amber-100/90">
                    {analysis.limitations.map((lim, i) => (
                      <li key={i}>{lim}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
