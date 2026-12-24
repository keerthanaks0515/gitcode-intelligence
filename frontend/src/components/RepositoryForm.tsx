import { useState, type FormEvent } from 'react';
import { AlertCircle, CheckCircle2, Loader2, PlusCircle } from 'lucide-react';
import { ApiError, extractErrorMessage } from '../lib/api';
import type { Repository, RepositoryCreatePayload } from '../types/api';

interface RepositoryFormProps {
  onCreate: (payload: RepositoryCreatePayload) => Promise<Repository>;
}

export function RepositoryForm({ onCreate }: RepositoryFormProps) {
  const [url, setUrl] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorTone, setErrorTone] = useState<'error' | 'warning'>('error');
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  function validateClientSide(rawUrl: string): string | null {
    const cleaned = rawUrl.trim();
    if (!cleaned) {
      return 'Repository URL is required.';
    }
    if (cleaned.length > 500) {
      return 'Repository URL must not exceed 500 characters.';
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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    const clientError = validateClientSide(url);
    if (clientError) {
      setErrorTone('error');
      setErrorMessage(clientError);
      return;
    }

    setSubmitting(true);
    try {
      const created = await onCreate({ url: url.trim() });
      setUrl('');
      setSuccessMessage(
        `Registered ${created.owner}/${created.name} (${created.provider}).`
      );
    } catch (error) {
      if (error instanceof ApiError && (error.status === 409 || error.status === 403)) {
        setErrorTone('warning');
      } else {
        setErrorTone('error');
      }
      setErrorMessage(extractErrorMessage(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="register-repo-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="border-b border-borderSubtle pb-4">
        <h2 id="register-repo-heading" className="text-base font-semibold text-slate-100">
          Register GitHub Repository
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          Submit a canonical <code className="font-mono text-slate-300">https://github.com/owner/repo</code>{' '}
          URL. The backend validates, normalizes, and derives owner, name, and provider automatically.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="mt-4 space-y-4" noValidate>
        <div>
          <label htmlFor="repo-url" className="mb-1.5 block text-xs font-medium text-slate-300">
            GitHub Repository URL
          </label>
          <input
            id="repo-url"
            name="url"
            type="url"
            value={url}
            onChange={(e) => {
              setUrl(e.target.value);
              if (errorMessage) setErrorMessage(null);
              if (successMessage) setSuccessMessage(null);
            }}
            placeholder="https://github.com/owner/repository"
            disabled={submitting}
            className="w-full rounded-lg border border-slate-700 bg-slate-900/80 px-3 py-2 font-mono text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20 disabled:opacity-60"
          />
          <p className="mt-1.5 text-[11px] text-slate-500">
            No cloning, GitHub API calls, or code execution happen in Phase 1.
          </p>
        </div>

        {errorMessage && (
          <div
            role="alert"
            className={`flex items-start gap-2.5 rounded-lg border p-3 text-xs ${
              errorTone === 'warning'
                ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                : 'border-rose-500/30 bg-rose-500/10 text-rose-200'
            }`}
          >
            <AlertCircle
              className={`mt-0.5 h-4 w-4 shrink-0 ${
                errorTone === 'warning' ? 'text-amber-400' : 'text-rose-400'
              }`}
            />
            <span>{errorMessage}</span>
          </div>
        )}

        {successMessage && (
          <div
            role="status"
            className="flex items-start gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200"
          >
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <span>{successMessage}</span>
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400/50 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Registering...
            </>
          ) : (
            <>
              <PlusCircle className="h-4 w-4" />
              Register Repository
            </>
          )}
        </button>
      </form>
    </section>
  );
}
