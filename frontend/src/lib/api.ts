import type {
  AIStatusResponse,
  AnalysisHistoryItem,
  AnalysisStatusResponse,
  ApiErrorEnvelope,
  ChatMessage,
  ChatResponse,
  CodeSymbolItem,
  Conversation,
  FileChange,
  GitHubRepositoryMetadata,
  GraphAnalysisRun,
  GraphOverviewResponse,
  ImpactAnalysisResponse,
  IncrementalAnalysisRun,
  KnowledgeIndexStatus,
  LivenessResponse,
  PaginatedResponse,
  ReadinessResponse,
  Repository,
  RepositoryAnalysis,
  RepositoryCreatePayload,
  RepositoryDependency,
  RepositoryFile,
  RepositoryInsight,
  RepositoryLanguage,
  RepositoryListResponse,
  RepositorySnapshot,
  RepositoryTechnology,
} from '../types/api';

// Always use relative /api/v1 paths (proxied by Vite in dev, served directly by FastAPI in prod).
const API_BASE = '/api/v1';

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

async function parseErrorEnvelope(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as ApiErrorEnvelope;
    if (body?.error?.message) {
      return new ApiError(
        body.error.message,
        body.error.code ?? 'API_ERROR',
        response.status
      );
    }
  } catch {
    // Response was not JSON; fall back to status text below.
  }
  return new ApiError(
    `Request failed with status ${response.status}.`,
    'HTTP_ERROR',
    response.status
  );
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError(
      'Unable to reach the backend API. Verify the server is running.',
      'NETWORK_ERROR',
      0
    );
  }

  if (!response.ok) {
    throw await parseErrorEnvelope(response);
  }

  return (await response.json()) as T;
}

export function extractErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return 'An unexpected error occurred.';
}

export async function fetchLiveness(): Promise<LivenessResponse> {
  return requestJson<LivenessResponse>('/health/live');
}

export async function fetchReadiness(): Promise<ReadinessResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/health/ready`, {
      headers: { Accept: 'application/json' },
    });
  } catch {
    throw new ApiError(
      'Unable to reach the backend API. Verify the server is running.',
      'NETWORK_ERROR',
      0
    );
  }

  if (response.status === 200 || response.status === 503) {
    return (await response.json()) as ReadinessResponse;
  }

  throw await parseErrorEnvelope(response);
}

export async function fetchRepositories(): Promise<RepositoryListResponse> {
  return requestJson<RepositoryListResponse>('/repositories');
}

export async function createRepository(
  payload: RepositoryCreatePayload
): Promise<Repository> {
  return requestJson<Repository>('/repositories', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function fetchGitHubMetadata(
  url: string
): Promise<GitHubRepositoryMetadata> {
  return requestJson<GitHubRepositoryMetadata>('/github/metadata', {
    method: 'POST',
    body: JSON.stringify({ url }),
  });
}

export async function analyzeRepository(
  repositoryId: string,
  force = false
): Promise<RepositoryAnalysis> {
  const query = force ? '?force=true' : '';
  return requestJson<RepositoryAnalysis>(
    `/repositories/${repositoryId}/analyze${query}`,
    { method: 'POST' }
  );
}

export async function fetchAnalysisStatus(
  repositoryId: string
): Promise<AnalysisStatusResponse> {
  return requestJson<AnalysisStatusResponse>(
    `/repositories/${repositoryId}/analysis/status`
  );
}

export async function fetchAnalysis(
  repositoryId: string
): Promise<RepositoryAnalysis> {
  return requestJson<RepositoryAnalysis>(
    `/repositories/${repositoryId}/analysis`
  );
}

export async function fetchAnalysisFiles(
  repositoryId: string,
  limit = 500
): Promise<PaginatedResponse<RepositoryFile>> {
  return requestJson<PaginatedResponse<RepositoryFile>>(
    `/repositories/${repositoryId}/files?limit=${limit}`
  );
}

export async function fetchAnalysisLanguages(
  repositoryId: string
): Promise<PaginatedResponse<RepositoryLanguage>> {
  return requestJson<PaginatedResponse<RepositoryLanguage>>(
    `/repositories/${repositoryId}/languages`
  );
}

export async function fetchAnalysisTechnologies(
  repositoryId: string
): Promise<PaginatedResponse<RepositoryTechnology>> {
  return requestJson<PaginatedResponse<RepositoryTechnology>>(
    `/repositories/${repositoryId}/technologies`
  );
}

export async function fetchAnalysisDependencies(
  repositoryId: string,
  limit = 500
): Promise<PaginatedResponse<RepositoryDependency>> {
  return requestJson<PaginatedResponse<RepositoryDependency>>(
    `/repositories/${repositoryId}/dependencies?limit=${limit}`
  );
}

export async function fetchAnalysisInsights(
  repositoryId: string,
  limit = 100
): Promise<PaginatedResponse<RepositoryInsight>> {
  return requestJson<PaginatedResponse<RepositoryInsight>>(
    `/repositories/${repositoryId}/insights?limit=${limit}`
  );
}

export async function triggerIncrementalAnalysis(
  repositoryId: string
): Promise<IncrementalAnalysisRun> {
  return requestJson<IncrementalAnalysisRun>(
    `/repositories/${repositoryId}/incremental-analyze`,
    { method: 'POST' }
  );
}

export async function fetchSnapshots(
  repositoryId: string
): Promise<PaginatedResponse<RepositorySnapshot>> {
  return requestJson<PaginatedResponse<RepositorySnapshot>>(
    `/repositories/${repositoryId}/snapshots`
  );
}

export async function fetchAnalysisHistory(
  repositoryId: string
): Promise<PaginatedResponse<AnalysisHistoryItem>> {
  return requestJson<PaginatedResponse<AnalysisHistoryItem>>(
    `/repositories/${repositoryId}/analysis/history`
  );
}

export async function fetchRepositoryChanges(
  repositoryId: string,
  options?: { runId?: string; changeType?: string; limit?: number }
): Promise<PaginatedResponse<FileChange>> {
  const params = new URLSearchParams();
  if (options?.runId) params.set('run_id', options.runId);
  if (options?.changeType && options.changeType !== 'ALL') {
    params.set('change_type', options.changeType);
  }
  params.set('limit', String(options?.limit ?? 200));
  return requestJson<PaginatedResponse<FileChange>>(
    `/repositories/${repositoryId}/changes?${params.toString()}`
  );
}

export async function fetchAIStatus(): Promise<AIStatusResponse> {
  return requestJson<AIStatusResponse>('/ai/status');
}

export async function fetchKnowledgeIndexStatus(
  repositoryId: string
): Promise<KnowledgeIndexStatus> {
  return requestJson<KnowledgeIndexStatus>(`/repositories/${repositoryId}/ai/index`);
}

export async function buildKnowledgeIndex(
  repositoryId: string,
  force = false
): Promise<KnowledgeIndexStatus> {
  const query = force ? '?force=true' : '';
  return requestJson<KnowledgeIndexStatus>(
    `/repositories/${repositoryId}/ai/index${query}`,
    { method: 'POST' }
  );
}

export async function fetchConversations(
  repositoryId: string
): Promise<PaginatedResponse<Conversation>> {
  return requestJson<PaginatedResponse<Conversation>>(
    `/repositories/${repositoryId}/ai/conversations`
  );
}

export async function fetchConversationMessages(
  repositoryId: string,
  conversationId: string
): Promise<PaginatedResponse<ChatMessage>> {
  return requestJson<PaginatedResponse<ChatMessage>>(
    `/repositories/${repositoryId}/ai/conversations/${conversationId}/messages`
  );
}

export async function sendRepositoryChat(
  repositoryId: string,
  question: string,
  conversationId?: string | null
): Promise<ChatResponse> {
  return requestJson<ChatResponse>(`/repositories/${repositoryId}/ai/chat`, {
    method: 'POST',
    body: JSON.stringify({
      question,
      conversation_id: conversationId ?? null,
    }),
  });
}

export async function buildRepositoryGraph(
  repositoryId: string,
  force = false
): Promise<GraphAnalysisRun> {
  const query = force ? '?force=true' : '';
  return requestJson<GraphAnalysisRun>(
    `/repositories/${repositoryId}/graph/analyze${query}`,
    { method: 'POST' }
  );
}

export async function fetchRepositoryGraph(
  repositoryId: string
): Promise<GraphOverviewResponse> {
  return requestJson<GraphOverviewResponse>(
    `/repositories/${repositoryId}/graph`
  );
}

export async function fetchRepositorySymbols(
  repositoryId: string,
  limit = 200
): Promise<PaginatedResponse<CodeSymbolItem>> {
  return requestJson<PaginatedResponse<CodeSymbolItem>>(
    `/repositories/${repositoryId}/symbols?limit=${limit}`
  );
}

export async function fetchRepositoryImpact(
  repositoryId: string,
  target: string,
  maxDepth = 4
): Promise<ImpactAnalysisResponse> {
  const params = new URLSearchParams({
    target,
    max_depth: String(maxDepth),
  });
  return requestJson<ImpactAnalysisResponse>(
    `/repositories/${repositoryId}/impact?${params.toString()}`
  );
}
