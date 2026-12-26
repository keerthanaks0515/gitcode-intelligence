import { useCallback, useEffect, useState } from 'react';
import { Code2 } from 'lucide-react';
import {
  AiAssistantPanel,
  type AiBundleState,
} from './components/AiAssistantPanel';
import {
  AnalysisWorkspace,
  type AnalysisBundleState,
} from './components/AnalysisWorkspace';
import {
  CodeIntelligenceGraphPanel,
  type GraphBundleState,
} from './components/CodeIntelligenceGraphPanel';
import { GitHubMetadataPanel } from './components/GitHubMetadataPanel';
import {
  IncrementalPanel,
  type IncrementalBundleState,
} from './components/IncrementalPanel';
import { RepositoryForm } from './components/RepositoryForm';
import { RepositoryList } from './components/RepositoryList';
import { SystemStatusPanel, type SystemStatusState } from './components/SystemStatusPanel';
import {
  analyzeRepository,
  buildKnowledgeIndex,
  buildRepositoryGraph,
  createRepository,
  extractErrorMessage,
  fetchAIStatus,
  fetchAnalysisDependencies,
  fetchAnalysisFiles,
  fetchAnalysisHistory,
  fetchAnalysisInsights,
  fetchAnalysisLanguages,
  fetchAnalysisTechnologies,
  fetchConversationMessages,
  fetchConversations,
  fetchGitHubMetadata,
  fetchKnowledgeIndexStatus,
  fetchLiveness,
  fetchReadiness,
  fetchRepositories,
  fetchRepositoryChanges,
  fetchRepositoryGraph,
  fetchRepositoryImpact,
  fetchRepositorySymbols,
  sendRepositoryChat,
  triggerIncrementalAnalysis,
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

const EMPTY_INCREMENTAL_STATE: IncrementalBundleState = {
  loading: false,
  running: false,
  error: null,
  history: [],
  selectedRunId: null,
  changes: [],
};

const EMPTY_AI_STATE: AiBundleState = {
  loading: false,
  indexing: false,
  sending: false,
  error: null,
  aiStatus: null,
  indexStatus: null,
  conversations: [],
  activeConversationId: null,
  messages: [],
};

const EMPTY_GRAPH_STATE: GraphBundleState = {
  loading: false,
  running: false,
  impactLoading: false,
  error: null,
  impactError: null,
  run: null,
  nodes: [],
  edges: [],
  symbols: [],
  impact: null,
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
  const [incrementalState, setIncrementalState] =
    useState<IncrementalBundleState>(EMPTY_INCREMENTAL_STATE);
  const [aiState, setAiState] = useState<AiBundleState>(EMPTY_AI_STATE);
  const [graphState, setGraphState] = useState<GraphBundleState>(EMPTY_GRAPH_STATE);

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

  const loadIncrementalBundle = useCallback(
    async (repo: Repository, runId?: string) => {
      setIncrementalState((prev) => ({
        ...prev,
        loading: true,
        error: null,
      }));
      try {
        const [historyRes, changesRes] = await Promise.all([
          fetchAnalysisHistory(repo.id),
          fetchRepositoryChanges(repo.id, { runId }),
        ]);
        setIncrementalState({
          loading: false,
          running: false,
          error: null,
          history: historyRes.items,
          selectedRunId: runId ?? historyRes.items[0]?.run.id ?? null,
          changes: changesRes.items,
        });
      } catch (error) {
        setIncrementalState((prev) => ({
          ...prev,
          loading: false,
          running: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    []
  );

  const handleRunIncremental = useCallback(
    async (repo: Repository) => {
      setSelectedRepo(repo);
      setIncrementalState((prev) => ({
        ...prev,
        running: true,
        error: null,
      }));
      try {
        const run = await triggerIncrementalAnalysis(repo.id);
        await loadIncrementalBundle(repo, run.id);
      } catch (error) {
        setIncrementalState((prev) => ({
          ...prev,
          running: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    [loadIncrementalBundle]
  );

  const loadAiBundle = useCallback(
    async (repo: Repository, conversationId?: string | null) => {
      setAiState((prev) => ({ ...prev, loading: true, error: null }));
      try {
        const [aiStatus, indexStatus, convsRes] = await Promise.all([
          fetchAIStatus(),
          fetchKnowledgeIndexStatus(repo.id),
          fetchConversations(repo.id),
        ]);
        const targetConvId =
          conversationId !== undefined
            ? conversationId
            : convsRes.items[0]?.id ?? null;
        const messages = targetConvId
          ? (await fetchConversationMessages(repo.id, targetConvId)).items
          : [];
        setAiState({
          loading: false,
          indexing: false,
          sending: false,
          error: null,
          aiStatus,
          indexStatus,
          conversations: convsRes.items,
          activeConversationId: targetConvId,
          messages,
        });
      } catch (error) {
        setAiState((prev) => ({
          ...prev,
          loading: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    []
  );

  const handleBuildAiIndex = useCallback(
    async (repo: Repository, force = false) => {
      setAiState((prev) => ({ ...prev, indexing: true, error: null }));
      try {
        const indexStatus = await buildKnowledgeIndex(repo.id, force);
        setAiState((prev) => ({
          ...prev,
          indexing: false,
          indexStatus,
        }));
      } catch (error) {
        setAiState((prev) => ({
          ...prev,
          indexing: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    []
  );

  const handleSelectConversation = useCallback(
    async (conversationId: string | null) => {
      if (!selectedRepo) return;
      if (!conversationId) {
        setAiState((prev) => ({
          ...prev,
          activeConversationId: null,
          messages: [],
          error: null,
        }));
        return;
      }
      setAiState((prev) => ({ ...prev, loading: true, error: null }));
      try {
        const res = await fetchConversationMessages(selectedRepo.id, conversationId);
        setAiState((prev) => ({
          ...prev,
          loading: false,
          activeConversationId: conversationId,
          messages: res.items,
        }));
      } catch (error) {
        setAiState((prev) => ({
          ...prev,
          loading: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    [selectedRepo]
  );

  const handleSendAiQuestion = useCallback(
    async (repo: Repository, question: string) => {
      setAiState((prev) => ({ ...prev, sending: true, error: null }));
      try {
        const res = await sendRepositoryChat(
          repo.id,
          question,
          aiState.activeConversationId
        );
        const convsRes = await fetchConversations(repo.id);
        setAiState((prev) => ({
          ...prev,
          sending: false,
          conversations: convsRes.items,
          activeConversationId: res.conversation.id,
          messages: [...prev.messages, res.user_message, res.assistant_message],
        }));
      } catch (error) {
        setAiState((prev) => ({
          ...prev,
          sending: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    [aiState.activeConversationId]
  );

  const loadGraphBundle = useCallback(async (repo: Repository) => {
    setGraphState((prev) => ({ ...prev, loading: true, error: null }));
    try {
      const [graphRes, symbolsRes] = await Promise.all([
        fetchRepositoryGraph(repo.id),
        fetchRepositorySymbols(repo.id),
      ]);
      setGraphState((prev) => ({
        ...prev,
        loading: false,
        error: null,
        run: graphRes.run,
        nodes: graphRes.nodes,
        edges: graphRes.edges,
        symbols: symbolsRes.items,
      }));
    } catch (error) {
      setGraphState((prev) => ({
        ...prev,
        loading: false,
        error: extractErrorMessage(error),
      }));
    }
  }, []);

  const handleBuildGraph = useCallback(
    async (repo: Repository, force = false) => {
      setGraphState((prev) => ({ ...prev, running: true, error: null }));
      try {
        await buildRepositoryGraph(repo.id, force);
        await loadGraphBundle(repo);
        setGraphState((prev) => ({ ...prev, running: false }));
      } catch (error) {
        setGraphState((prev) => ({
          ...prev,
          running: false,
          error: extractErrorMessage(error),
        }));
      }
    },
    [loadGraphBundle]
  );

  const handleAnalyzeImpact = useCallback(
    async (repo: Repository, target: string) => {
      setGraphState((prev) => ({
        ...prev,
        impactLoading: true,
        impactError: null,
      }));
      try {
        const impact = await fetchRepositoryImpact(repo.id, target);
        setGraphState((prev) => ({
          ...prev,
          impactLoading: false,
          impact,
        }));
      } catch (error) {
        setGraphState((prev) => ({
          ...prev,
          impactLoading: false,
          impactError: extractErrorMessage(error),
        }));
      }
    },
    []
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
        void loadIncrementalBundle(repo);
        void loadAiBundle(repo);
        void loadGraphBundle(repo);
      } catch (error) {
        setAnalysisState((prev) => ({
          ...prev,
          loading: false,
          running: false,
          error: extractErrorMessage(error),
        }));
        void loadAiBundle(repo);
        void loadGraphBundle(repo);
      }
    },
    [loadIncrementalBundle, loadAiBundle, loadGraphBundle]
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
                Phase 5 — Advanced Code Intelligence & Dependency Graph
              </p>
            </div>
          </div>
          <span className="rounded-full border border-sky-500/40 bg-sky-500/15 px-3 py-1 text-xs font-medium text-sky-200">
            Phase 5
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

        <IncrementalPanel
          repository={selectedRepo}
          state={incrementalState}
          onRunIncremental={(repo) => void handleRunIncremental(repo)}
          onSelectRun={(runId) => {
            if (selectedRepo) {
              void loadIncrementalBundle(selectedRepo, runId);
            }
          }}
        />

        <AiAssistantPanel
          repository={selectedRepo}
          state={aiState}
          onBuildIndex={(repo, force) => void handleBuildAiIndex(repo, force)}
          onSelectConversation={(convId) => void handleSelectConversation(convId)}
          onSendQuestion={(repo, q) => void handleSendAiQuestion(repo, q)}
        />

        <CodeIntelligenceGraphPanel
          repository={selectedRepo}
          state={graphState}
          onBuildGraph={(repo, force) => void handleBuildGraph(repo, force)}
          onAnalyzeImpact={(repo, target) => void handleAnalyzeImpact(repo, target)}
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
