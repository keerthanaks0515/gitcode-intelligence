import { AlertCircle, ExternalLink, FolderGit2, RefreshCw } from 'lucide-react';
import type { Repository } from '../types/api';
import { StatusBadge } from './StatusBadge';

interface RepositoryListProps {
  repositories: Repository[];
  total: number;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onInspect?: (url: string) => void;
  onAnalyze?: (repo: Repository) => void;
  selectedRepositoryId?: string | null;
}

function formatDate(iso: string): string {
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

export function RepositoryList({
  repositories,
  total,
  loading,
  error,
  onRetry,
  onInspect,
  onAnalyze,
  selectedRepositoryId,
}: RepositoryListProps) {
  return (
    <section
      aria-labelledby="repo-list-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <h2 id="repo-list-heading" className="text-base font-semibold text-slate-100">
            Registered Repositories
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            {loading
              ? 'Loading records from PostgreSQL...'
              : `${total} ${total === 1 ? 'record' : 'records'} stored in database`}
          </p>
        </div>
        <button
          type="button"
          onClick={onRetry}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-sky-500/60 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Reload
        </button>
      </div>

      {loading && (
        <div className="mt-4 space-y-3" aria-label="Loading repositories">
          {[1, 2, 3].map((row) => (
            <div
              key={row}
              className="h-16 animate-pulse rounded-lg border border-borderSubtle/60 bg-slate-900/50"
            />
          ))}
        </div>
      )}

      {!loading && error && (
        <div
          role="alert"
          className="mt-4 flex flex-col items-start gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <div>
              <p className="font-medium">Could not load repositories</p>
              <p className="mt-0.5 text-xs text-rose-200/80">{error}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onRetry}
            className="rounded-md border border-rose-400/40 bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-100 transition hover:bg-rose-500/30"
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && repositories.length === 0 && (
        <div className="mt-4 flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-700 bg-slate-900/40 px-6 py-12 text-center">
          <FolderGit2 className="h-10 w-10 text-slate-500" />
          <h3 className="mt-3 text-sm font-medium text-slate-200">
            No repositories registered yet
          </h3>
          <p className="mt-1 max-w-sm text-xs text-slate-400">
            Submit a GitHub repository URL to store your first normalized record in PostgreSQL.
          </p>
        </div>
      )}

      {!loading && !error && repositories.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[540px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-borderSubtle text-xs uppercase tracking-wider text-slate-400">
                <th className="pb-3 pr-4 font-medium">Repository</th>
                <th className="pb-3 pr-4 font-medium">Provider</th>
                <th className="pb-3 pr-4 font-medium">Created</th>
                {(onInspect || onAnalyze) && (
                  <th className="pb-3 text-right font-medium">Actions</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-borderSubtle/70">
              {repositories.map((repo) => {
                const isSelected = selectedRepositoryId === repo.id;
                return (
                  <tr
                    key={repo.id}
                    className={`transition hover:bg-slate-800/30 ${
                      isSelected ? 'bg-sky-500/10' : ''
                    }`}
                  >
                    <td className="py-3.5 pr-4">
                      <div className="font-medium text-slate-100">
                        <span className="text-slate-400">{repo.owner}/</span>
                        {repo.name}
                      </div>
                      <a
                        href={repo.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-0.5 inline-flex items-center gap-1 font-mono text-xs text-sky-400 transition hover:text-sky-300"
                      >
                        <span className="max-w-xs truncate">{repo.normalized_url}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    </td>
                    <td className="py-3.5 pr-4">
                      <StatusBadge tone="info">{repo.provider}</StatusBadge>
                    </td>
                    <td className="py-3.5 pr-4 text-xs text-slate-400">
                      {formatDate(repo.created_at)}
                    </td>
                    {(onInspect || onAnalyze) && (
                      <td className="py-3.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          {onInspect && (
                            <button
                              type="button"
                              onClick={() => onInspect(repo.url)}
                              className="rounded-md border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs font-medium text-sky-300 transition hover:border-sky-500/50 hover:bg-slate-800"
                            >
                              Inspect
                            </button>
                          )}
                          {onAnalyze && (
                            <button
                              type="button"
                              onClick={() => onAnalyze(repo)}
                              className="rounded-md border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25"
                            >
                              Analyze
                            </button>
                          )}
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
