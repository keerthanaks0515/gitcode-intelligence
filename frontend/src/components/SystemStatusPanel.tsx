import { Database, RefreshCw, Server } from 'lucide-react';
import type { LivenessResponse, ReadinessResponse } from '../types/api';
import { StatusBadge } from './StatusBadge';

export interface SystemStatusState {
  loading: boolean;
  liveness: LivenessResponse | null;
  livenessError: string | null;
  readiness: ReadinessResponse | null;
  readinessError: string | null;
  lastChecked: string | null;
}

interface SystemStatusPanelProps {
  status: SystemStatusState;
  onRefresh: () => void;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return 'Not checked yet';
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function SystemStatusPanel({ status, onRefresh }: SystemStatusPanelProps) {
  const apiConnected =
    !status.loading && !status.livenessError && status.liveness?.status === 'ok';
  const dbReady =
    !status.loading &&
    !status.readinessError &&
    status.readiness?.status === 'ready' &&
    status.readiness?.database === 'connected';

  return (
    <section
      aria-label="System connectivity status"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
            System Connectivity
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Live checks against{' '}
            <code className="font-mono text-slate-300">/api/v1/health/live</code> and{' '}
            <code className="font-mono text-slate-300">/api/v1/health/ready</code>
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-400">
            Last checked:{' '}
            <span className="text-slate-200">{formatTimestamp(status.lastChecked)}</span>
          </span>
          <button
            type="button"
            onClick={onRefresh}
            disabled={status.loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-sky-500/60 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${status.loading ? 'animate-spin' : ''}`} />
            {status.loading ? 'Checking...' : 'Refresh'}
          </button>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/60 p-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-slate-200">
              <Server className="h-4 w-4 text-sky-400" />
              <span className="text-sm font-medium">Backend API</span>
            </div>
            {status.loading ? (
              <StatusBadge tone="neutral">Checking</StatusBadge>
            ) : apiConnected ? (
              <StatusBadge tone="success">Connected</StatusBadge>
            ) : (
              <StatusBadge tone="danger">Unreachable</StatusBadge>
            )}
          </div>
          <p className="mt-2 text-xs text-slate-400">
            {status.loading
              ? 'Pinging FastAPI liveness endpoint...'
              : apiConnected && status.liveness
                ? `${status.liveness.service} (${status.liveness.environment})`
                : status.livenessError ?? 'Backend did not return an OK status.'}
          </p>
        </div>

        <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/60 p-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-slate-200">
              <Database className="h-4 w-4 text-indigo-400" />
              <span className="text-sm font-medium">PostgreSQL Database</span>
            </div>
            {status.loading ? (
              <StatusBadge tone="neutral">Checking</StatusBadge>
            ) : dbReady ? (
              <StatusBadge tone="success">Ready</StatusBadge>
            ) : (
              <StatusBadge tone="danger">Not Ready</StatusBadge>
            )}
          </div>
          <p className="mt-2 text-xs text-slate-400">
            {status.loading
              ? 'Verifying repositories table is queryable...'
              : dbReady
                ? 'Database connected and repositories table is queryable.'
                : status.readinessError ??
                  'Database is unavailable or migrations have not been applied.'}
          </p>
        </div>
      </div>
    </section>
  );
}
