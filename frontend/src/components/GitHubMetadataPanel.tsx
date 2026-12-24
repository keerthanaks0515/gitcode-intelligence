import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Calendar,
  Clock,
  Code,
  ExternalLink,
  GitBranch,
  GitFork,
  Loader2,
  Search,
  Star,
} from 'lucide-react';
import { extractErrorMessage } from '../lib/api';
import type { GitHubRepositoryMetadata } from '../types/api';
import { StatusBadge } from './StatusBadge';

interface GitHubMetadataPanelProps {
  selectedUrl: string | null;
  onInspect: (url: string) => Promise<GitHubRepositoryMetadata>;
}

function formatDateTime(iso: string): string {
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

export function GitHubMetadataPanel({
  selectedUrl,
  onInspect,
}: GitHubMetadataPanelProps) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [metadata, setMetadata] = useState<GitHubRepositoryMetadata | null>(null);

  function validateUrl(raw: string): string | null {
    const cleaned = raw.trim();
    if (!cleaned) {
      return 'GitHub repository URL is required.';
    }
    let parsed: URL;
    try {
      parsed = new URL(cleaned);
    } catch {
      return 'Enter a valid https://github.com/{owner}/{repo} URL.';
    }
    if (parsed.protocol !== 'https:') {
      return 'Only https:// GitHub repository URLs are accepted.';
    }
    if (parsed.hostname.toLowerCase() !== 'github.com') {
      return 'Only github.com repository URLs are accepted.';
    }
    if (parsed.username || parsed.password) {
      return 'Repository URL must not contain embedded credentials.';
    }
    if (parsed.search || parsed.hash) {
      return 'Repository URL must not include query strings or fragments.';
    }
    const segments = parsed.pathname.replace(/\/+$/, '').split('/').filter(Boolean);
    if (segments.length !== 2) {
      return 'Repository URL must match https://github.com/{owner}/{repo}.';
    }
    return null;
  }

  async function runInspect(targetUrl: string) {
    setError(null);
    const clientError = validateUrl(targetUrl);
    if (clientError) {
      setMetadata(null);
      setError(clientError);
      return;
    }

    setLoading(true);
    try {
      const result = await onInspect(targetUrl.trim());
      setMetadata(result);
    } catch (err) {
      setMetadata(null);
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (selectedUrl) {
      setUrl(selectedUrl);
      void runInspect(selectedUrl);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedUrl]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runInspect(url);
  }

  return (
    <section
      aria-labelledby="github-inspector-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <h2
            id="github-inspector-heading"
            className="text-base font-semibold text-slate-100"
          >
            Public GitHub Repository Metadata
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Retrieves live public repository metadata via FastAPI without authentication or
            cloning.
          </p>
        </div>
        <StatusBadge tone="info">Public REST API</StatusBadge>
      </div>

      <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-3 sm:flex-row" noValidate>
        <div className="flex-1">
          <label htmlFor="github-inspect-url" className="sr-only">
            Public GitHub URL to Inspect
          </label>
          <input
            id="github-inspect-url"
            name="inspectUrl"
            type="url"
            value={url}
            onChange={(e) => {
              setUrl(e.target.value);
              if (error) setError(null);
            }}
            placeholder="https://github.com/owner/repository"
            disabled={loading}
            className="w-full rounded-lg border border-slate-700 bg-slate-900/80 px-3 py-2 font-mono text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20 disabled:opacity-60"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-lg border border-sky-500/40 bg-sky-500/15 px-4 py-2 text-sm font-medium text-sky-200 transition hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Fetching...
            </>
          ) : (
            <>
              <Search className="h-4 w-4" />
              Fetch Metadata
            </>
          )}
        </button>
      </form>

      {error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {!loading && !error && metadata && (
        <div className="mt-4 rounded-lg border border-borderSubtle/80 bg-slate-900/60 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold text-slate-100">
                  <span className="text-slate-400">{metadata.owner} / </span>
                  {metadata.name}
                </h3>
                <a
                  href={metadata.html_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`Open ${metadata.owner}/${metadata.name} on GitHub`}
                  className="text-sky-400 transition hover:text-sky-300"
                >
                  <ExternalLink className="h-4 w-4" />
                </a>
              </div>
              <p className="mt-1 text-sm text-slate-300">
                {metadata.description ?? 'No description provided.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs font-medium text-slate-200">
                <Star className="h-3.5 w-3.5 text-amber-400" />
                {metadata.stars.toLocaleString()}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs font-medium text-slate-200">
                <GitFork className="h-3.5 w-3.5 text-sky-400" />
                {metadata.forks.toLocaleString()}
              </span>
            </div>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 border-t border-borderSubtle/70 pt-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="flex items-center gap-2 text-slate-300">
              <Code className="h-3.5 w-3.5 text-indigo-400" />
              <div>
                <dt className="text-slate-500">Primary Language</dt>
                <dd className="font-medium text-slate-200">
                  {metadata.primary_language ?? 'Not specified'}
                </dd>
              </div>
            </div>

            <div className="flex items-center gap-2 text-slate-300">
              <GitBranch className="h-3.5 w-3.5 text-emerald-400" />
              <div>
                <dt className="text-slate-500">Default Branch</dt>
                <dd className="font-mono font-medium text-slate-200">
                  {metadata.default_branch}
                </dd>
              </div>
            </div>

            <div className="flex items-center gap-2 text-slate-300">
              <Calendar className="h-3.5 w-3.5 text-sky-400" />
              <div>
                <dt className="text-slate-500">Created</dt>
                <dd className="font-medium text-slate-200">
                  {formatDateTime(metadata.created_at)}
                </dd>
              </div>
            </div>

            <div className="flex items-center gap-2 text-slate-300">
              <Clock className="h-3.5 w-3.5 text-amber-400" />
              <div>
                <dt className="text-slate-500">Last Updated</dt>
                <dd className="font-medium text-slate-200">
                  {formatDateTime(metadata.updated_at)}
                </dd>
              </div>
            </div>
          </dl>
        </div>
      )}
    </section>
  );
}
