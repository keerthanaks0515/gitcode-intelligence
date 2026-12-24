import { useCallback, useEffect, useState } from 'react';
import { Code2 } from 'lucide-react';
import {
  AnalysisWorkspace,
  type AnalysisBundleState,
} from './components/AnalysisWorkspace';
import { GitHubMetadataPanel } from './components/GitHubMetadataPanel';
import { RepositoryForm } from './components/RepositoryForm';
import { RepositoryList } from './components/RepositoryList';
import { SystemStatusPanel, type SystemStatusState } from './components/SystemStatusPanel';
import {
  analyzeRepository,
  createRepository,
  extractErrorMessage,
  fetchAnalysisDependencies,
  fetchAnalysisFiles,
  fetchAnalysisInsights,
  fetchAnalysisLanguages,
  fetchAnalysisTechnologies,
  fetchGitHubMetadata,
  fetchLiveness,
  fetchReadiness,
  fetchRepositories,
} from './lib/api';
import type { Repository, RepositoryCreatePayload } from './types/api';

const INITIAL_STATUS: SystemStatusState = {
  loading: true,
  liveness: null,
  livenessError: null,
  readiness: null,
  readinessError: null,
  lastChecked: null,
};

const EMPTY_ANALYSIS_STATE: AnalysisBundleState = {
  loading: false,
  running: false,
  error: null,
  analysis: null,
  files: [],
  languages: [],
  technologies: [],
  dependencies: [],
  insights: [],
};

export function App() {
  const [status, setStatus] = useState<SystemStatusState>(INITIAL_STATUS);
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [total, setTotal] = useState(0);
  const [reposLoading, setReposLoading] = useState(true);
  const [reposError, setReposError] = useState<string | null>(null);
  const [selectedInspectUrl, setSelectedInspectUrl] = useState<string | null>(null);
  const [selectedRepo, setSelectedRepo] = useState<Repository | null>(null);
  const [analysisState, setAnalysisState] =
    useState<AnalysisBundleState>(EMPTY_ANALYSIS_STATE);

  const loadSystemStatus = useCallback(async () => {
    setStatus((prev) => ({ ...prev, loading: true }));

    const [livenessResult, readinessResult] = await Promise.allSettled([
      fetchLiveness(),
      fetchReadiness(),
    ]);

    setStatus({
      loading: false,
      liveness: livenessResult.status === 'fulfilled' ? livenessResult.value : null,
      livenessError:
        livenessResult.status === 'rejected'
          ? extractErrorMessage(livenessResult.reason)
          : null,
      readiness: readinessResult.status === 'fulfilled' ? readinessResult.value : null,
      readinessError:
        readinessResult.status === 'rejected'
          ? extractErrorMessage(readinessResult.reason)
          : null,
      lastChecked: new Date().toISOString(),
    });
  }, []);

  const loadRepositories = useCallback(async () => {
    setReposLoading(true);
    setReposError(null);
    try {
      const data = await fetchRepositories();
      setRepositories(data.items);
      setTotal(data.total);
    } catch (error) {
      setReposError(extractErrorMessage(error));
    } finally {
      setReposLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSystemStatus();
    void loadRepositories();
  }, [loadSystemStatus, loadRepositories]);

  const handleCreateRepository = useCallback(
    async (payload: RepositoryCreatePayload): Promise<Repository> => {
      const created = await createRepository(payload);
      await loadRepositories();
      return created;
    },
    [loadRepositories]
  );

  const handleSelectAndAnalyze = useCallback(
    async (repo: Repository, force = false) => {
      setSelectedRepo(repo);
      setAnalysisState((prev) => ({
        ...prev,
        running: true,
        error: null,
      }));
      try {
        const analysis = await analyzeRepository(repo.id, force);
        const [filesRes, langRes, techRes, depRes, insightRes] = await Promise.all([
          fetchAnalysisFiles(repo.id),
          fetchAnalysisLanguages(repo.id),
          fetchAnalysisTechnologies(repo.id),
          fetchAnalysisDependencies(repo.id),
          fetchAnalysisInsights(repo.id),
        ]);
        setAnalysisState({
          loading: false,
          running: false,
          error: null,
          analysis,
          files: filesRes.items,
          languages: langRes.items,
          technologies: techRes.items,
          dependencies: depRes.items,
          insights: insightRes.items,
        });
      } catch (error) {
        setAnalysisState((prev) => ({
          ...prev,
          loading: false,
          running: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    []
  );

  return (
    <div className="min-h-screen bg-canvas text-slate-100">
      <header className="border-b border-borderSubtle bg-surface/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-sky-500/30 bg-sky-500/15 text-sky-400">
              <Code2 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-100">
                GitCode Intelligence
              </h1>
              <p className="text-xs text-slate-400">
                Phase 2 — GitHub Repository Integration &amp; Intelligence Engine
              </p>
            </div>
          </div>
          <span className="rounded-full border border-indigo-500/40 bg-indigo-500/15 px-3 py-1 text-xs font-medium text-indigo-200">
            Phase 2
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
        <SystemStatusPanel status={status} onRefresh={() => void loadSystemStatus()} />

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <RepositoryForm onCreate={handleCreateRepository} />
          </div>
          <div className="lg:col-span-7">
            <RepositoryList
              repositories={repositories}
              total={total}
              loading={reposLoading}
              error={reposError}
              onRetry={() => void loadRepositories()}
              onInspect={(url) => setSelectedInspectUrl(url)}
              onAnalyze={(repo) => {
                void handleSelectAndAnalyze(repo, false);
              }}
              selectedRepositoryId={selectedRepo?.id ?? null}
            />
          </div>
        </div>

        <AnalysisWorkspace
          repository={selectedRepo}
          state={analysisState}
          onRunAnalysis={(repo, force) => void handleSelectAndAnalyze(repo, force)}
        />

        <GitHubMetadataPanel
          selectedUrl={selectedInspectUrl}
          onInspect={fetchGitHubMetadata}
        />
      </main>
    </div>
  );
}

export default App;
