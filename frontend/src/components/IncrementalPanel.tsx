import { useMemo, useState } from 'react';
import {
  AlertCircle,
  GitCommit,
  History,
  Loader2,
  Play,
  RefreshCw,
} from 'lucide-react';
import type {
  AnalysisHistoryItem,
  ChangeType,
  FileChange,
  Repository,
} from '../types/api';
import { StatusBadge, type BadgeTone } from './StatusBadge';

export interface IncrementalBundleState {
  loading: boolean;
  running: boolean;
  error: string | null;
  history: AnalysisHistoryItem[];
  selectedRunId: string | null;
  changes: FileChange[];
}

interface IncrementalPanelProps {
  repository: Repository | null;
  state: IncrementalBundleState;
  onRunIncremental: (repository: Repository) => void;
  onSelectRun: (runId: string) => void;
}

type FilterTab = 'ALL' | ChangeType;

function changeTone(changeType: ChangeType): BadgeTone {
  switch (changeType) {
    case 'ADDED':
      return 'success';
    case 'MODIFIED':
      return 'warning';
    case 'DELETED':
      return 'danger';
    case 'UNCHANGED':
      return 'neutral';
  }
}

function runStatusTone(status: string | undefined): BadgeTone {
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

function formatDateTime(iso: string | null): string {
  if (!iso) return 'Not available';
  try {
    return new Date(iso).toLocaleString([], {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function IncrementalPanel({
  repository,
  state,
  onRunIncremental,
  onSelectRun,
}: IncrementalPanelProps) {
  const [filter, setFilter] = useState<FilterTab>('ALL');

  const activeItem = useMemo(() => {
    if (state.history.length === 0) return null;
    if (state.selectedRunId) {
      return (
        state.history.find((item) => item.run.id === state.selectedRunId) ??
        state.history[0]
      );
    }
    return state.history[0];
  }, [state.history, state.selectedRunId]);

  const filteredChanges = useMemo(() => {
    if (filter === 'ALL') return state.changes;
    return state.changes.filter((c) => c.change_type === filter);
  }, [state.changes, filter]);

  if (!repository) {
    return null;
  }

  const run = activeItem?.run ?? null;
  const snapshot = activeItem?.snapshot ?? null;
  const prevSnapshot = activeItem?.previous_snapshot ?? null;

  return (
    <section
      aria-labelledby="incremental-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2
              id="incremental-heading"
              className="text-base font-semibold text-slate-100"
            >
              Incremental Intelligence &amp; Snapshot Diff
            </h2>
            <StatusBadge tone={runStatusTone(run?.status)}>
              {state.running ? 'running' : run?.status ?? 'not_started'}
            </StatusBadge>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Compares SHA-256 file snapshots, reuses unchanged analysis, and tracks
            dependency impact.
          </p>
        </div>

        <button
          type="button"
          disabled={state.running || state.loading}
          onClick={() => onRunIncremental(repository)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {state.running ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Running Incremental...
            </>
          ) : run ? (
            <>
              <RefreshCw className="h-3.5 w-3.5" />
              Run Incremental Analysis
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5" />
              Create Initial Snapshot
            </>
          )}
        </button>
      </div>

      {(state.loading || state.running) && (
        <div
          role="status"
          className="mt-4 flex items-center gap-2.5 rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs text-sky-200"
        >
          <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
          <span>
            {state.running
              ? 'Fetching latest snapshot, computing SHA-256 diffs, and selectively re-analyzing changed files...'
              : 'Loading snapshot history and change records...'}
          </span>
        </div>
      )}

      {!state.loading && !state.running && state.error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{state.error}</span>
        </div>
      )}

      {!state.loading && !state.running && !state.error && !run && (
        <div className="mt-4 rounded-lg border border-dashed border-slate-700 bg-slate-900/40 p-6 text-center text-xs text-slate-400">
          No snapshots recorded yet. Click <strong>Create Initial Snapshot</strong> to
          baseline {repository.owner}/{repository.name}.
        </div>
      )}

      {!state.loading && !state.running && run && (
        <div className="mt-4 space-y-5">
          {/* Snapshot & History Selector */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4 lg:col-span-8">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-medium text-slate-200">
                  <GitCommit className="h-4 w-4 text-sky-400" />
                  <span>
                    Commit:{' '}
                    <code className="font-mono text-sky-300">
                      {snapshot?.commit_sha ? snapshot.commit_sha.slice(0, 12) : 'N/A'}
                    </code>{' '}
                    on <code className="font-mono text-slate-300">{snapshot?.branch_name ?? 'main'}</code>
                  </span>
                </div>
                <span className="text-[11px] text-slate-400">
                  Analyzed: {formatDateTime(run.completed_at ?? run.created_at)}
                </span>
              </div>

              <p className="mt-1.5 text-[11px] text-slate-400">
                Comparison:{' '}
                {prevSnapshot
                  ? `vs previous snapshot (${prevSnapshot.commit_sha ? prevSnapshot.commit_sha.slice(0, 12) : prevSnapshot.id.slice(0, 8)})`
                  : 'Initial baseline snapshot'}{' '}
                · Reused {run.reused_files_count} unchanged source file(s), re-analyzed{' '}
                {run.reanalyzed_files_count} file(s)
              </p>

              <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-5">
                <div className="rounded border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-center">
                  <div className="text-base font-semibold text-emerald-300">
                    {run.added_count}
                  </div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Added
                  </div>
                </div>
                <div className="rounded border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-center">
                  <div className="text-base font-semibold text-amber-300">
                    {run.modified_count}
                  </div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Modified
                  </div>
                </div>
                <div className="rounded border border-rose-500/20 bg-rose-500/5 px-3 py-2 text-center">
                  <div className="text-base font-semibold text-rose-300">
                    {run.deleted_count}
                  </div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Deleted
                  </div>
                </div>
                <div className="rounded border border-slate-700 bg-slate-800/40 px-3 py-2 text-center">
                  <div className="text-base font-semibold text-slate-200">
                    {run.unchanged_count}
                  </div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Unchanged
                  </div>
                </div>
                <div className="rounded border border-sky-500/20 bg-sky-500/5 px-3 py-2 text-center">
                  <div className="text-base font-semibold text-sky-300">
                    {run.renamed_count}
                  </div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">
                    Renamed
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4 lg:col-span-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <History className="h-3.5 w-3.5" />
                Snapshot History ({state.history.length})
              </div>
              <div className="mt-2.5 max-h-36 space-y-1.5 overflow-y-auto">
                {state.history.map((item) => {
                  const isSelected = item.run.id === run.id;
                  return (
                    <button
                      key={item.run.id}
                      type="button"
                      onClick={() => onSelectRun(item.run.id)}
                      className={`flex w-full items-center justify-between rounded border px-2.5 py-1.5 text-left text-[11px] transition ${
                        isSelected
                          ? 'border-sky-500/50 bg-sky-500/15 text-sky-100'
                          : 'border-slate-800 bg-slate-950/50 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <span className="font-mono">
                        {item.snapshot?.commit_sha
                          ? item.snapshot.commit_sha.slice(0, 8)
                          : item.run.id.slice(0, 8)}
                      </span>
                      <span className="text-slate-400">
                        +{item.run.added_count} ~{item.run.modified_count} -
                        {item.run.deleted_count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Change Explorer */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Change Explorer
              </h3>
              <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Change filters">
                {(
                  [
                    ['ALL', `All (${state.changes.length})`],
                    ['ADDED', `Added (${run.added_count})`],
                    ['MODIFIED', `Modified (${run.modified_count})`],
                    ['DELETED', `Deleted (${run.deleted_count})`],
                    ['UNCHANGED', `Unchanged (${run.unchanged_count})`],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setFilter(key)}
                    className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                      filter === key
                        ? 'border border-sky-500/50 bg-sky-500/20 text-sky-200'
                        : 'border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {filteredChanges.length === 0 ? (
              <p className="rounded-lg border border-dashed border-slate-700 p-4 text-center text-xs text-slate-400">
                No file changes match the selected filter.
              </p>
            ) : (
              <div className="max-h-72 overflow-auto rounded-lg border border-borderSubtle/80">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900/80 text-slate-400">
                    <tr className="border-b border-borderSubtle">
                      <th className="px-3 py-2 font-medium">Change</th>
                      <th className="px-3 py-2 font-medium">File Path</th>
                      <th className="px-3 py-2 font-medium">Affected Components</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borderSubtle/60">
                    {filteredChanges.map((ch) => (
                      <tr key={ch.id} className="hover:bg-slate-800/30">
                        <td className="px-3 py-2">
                          <StatusBadge tone={changeTone(ch.change_type)}>
                            {ch.is_renamed && ch.change_type === 'ADDED'
                              ? 'RENAMED'
                              : ch.change_type}
                          </StatusBadge>
                        </td>
                        <td className="px-3 py-2 font-mono text-slate-200">
                          {ch.file_path}
                          {ch.previous_path && (
                            <span className="ml-2 text-[11px] text-sky-300">
                              (from {ch.previous_path})
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-[11px] text-slate-400">
                          {ch.affected_components.length > 0
                            ? ch.affected_components.join(', ')
                            : 'none'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
