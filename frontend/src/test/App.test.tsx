import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import * as api from '../lib/api';
import { ApiError } from '../lib/api';
import type {
  AIStatusResponse,
  AnalysisHistoryItem,
  ChatResponse,
  FileChange,
  GitHubRepositoryMetadata,
  IncrementalAnalysisRun,
  KnowledgeIndexStatus,
  Repository,
  RepositoryAnalysis,
} from '../types/api';

vi.mock('../lib/api', async () => {
  const actual = await vi.importActual<typeof import('../lib/api')>('../lib/api');
  return {
    ...actual,
    fetchLiveness: vi.fn(),
    fetchReadiness: vi.fn(),
    fetchRepositories: vi.fn(),
    createRepository: vi.fn(),
    fetchGitHubMetadata: vi.fn(),
    analyzeRepository: vi.fn(),
    fetchAnalysis: vi.fn(),
    fetchAnalysisFiles: vi.fn(),
    fetchAnalysisLanguages: vi.fn(),
    fetchAnalysisTechnologies: vi.fn(),
    fetchAnalysisDependencies: vi.fn(),
    fetchAnalysisInsights: vi.fn(),
    triggerIncrementalAnalysis: vi.fn(),
    fetchAnalysisHistory: vi.fn(),
    fetchRepositoryChanges: vi.fn(),
    fetchAIStatus: vi.fn(),
    fetchKnowledgeIndexStatus: vi.fn(),
    buildKnowledgeIndex: vi.fn(),
    fetchConversations: vi.fn(),
    fetchConversationMessages: vi.fn(),
    sendRepositoryChat: vi.fn(),
    buildRepositoryGraph: vi.fn(),
    fetchRepositoryGraph: vi.fn(),
    fetchRepositorySymbols: vi.fn(),
    fetchRepositoryImpact: vi.fn(),
  };
});

const mockedFetchLiveness = vi.mocked(api.fetchLiveness);
const mockedFetchReadiness = vi.mocked(api.fetchReadiness);
const mockedFetchRepositories = vi.mocked(api.fetchRepositories);
const mockedCreateRepository = vi.mocked(api.createRepository);
const mockedFetchGitHubMetadata = vi.mocked(api.fetchGitHubMetadata);
const mockedAnalyzeRepository = vi.mocked(api.analyzeRepository);
const mockedFetchAnalysisFiles = vi.mocked(api.fetchAnalysisFiles);
const mockedFetchAnalysisLanguages = vi.mocked(api.fetchAnalysisLanguages);
const mockedFetchAnalysisTechnologies = vi.mocked(api.fetchAnalysisTechnologies);
const mockedFetchAnalysisDependencies = vi.mocked(api.fetchAnalysisDependencies);
const mockedFetchAnalysisInsights = vi.mocked(api.fetchAnalysisInsights);
const mockedTriggerIncrementalAnalysis = vi.mocked(api.triggerIncrementalAnalysis);
const mockedFetchAnalysisHistory = vi.mocked(api.fetchAnalysisHistory);
const mockedFetchRepositoryChanges = vi.mocked(api.fetchRepositoryChanges);
const mockedFetchAIStatus = vi.mocked(api.fetchAIStatus);
const mockedFetchKnowledgeIndexStatus = vi.mocked(api.fetchKnowledgeIndexStatus);
const mockedBuildKnowledgeIndex = vi.mocked(api.buildKnowledgeIndex);
const mockedFetchConversations = vi.mocked(api.fetchConversations);
const mockedSendRepositoryChat = vi.mocked(api.sendRepositoryChat);
const mockedBuildRepositoryGraph = vi.mocked(api.buildRepositoryGraph);
const mockedFetchRepositoryGraph = vi.mocked(api.fetchRepositoryGraph);
const mockedFetchRepositorySymbols = vi.mocked(api.fetchRepositorySymbols);
const mockedFetchRepositoryImpact = vi.mocked(api.fetchRepositoryImpact);

const sampleRepo: Repository = {
  id: '11111111-1111-1111-1111-111111111111',
  url: 'https://github.com/OctoCat/Hello-World',
  normalized_url: 'https://github.com/octocat/hello-world',
  provider: 'github',
  owner: 'OctoCat',
  name: 'Hello-World',
  created_at: '2026-12-23T10:00:00Z',
};

const sampleMetadata: GitHubRepositoryMetadata = {
  name: 'Hello-World',
  owner: 'OctoCat',
  description: 'My first repository on GitHub!',
  primary_language: 'TypeScript',
  stars: 2540,
  forks: 1820,
  default_branch: 'main',
  created_at: '2011-01-26T19:01:12Z',
  updated_at: '2026-12-20T08:30:00Z',
  html_url: 'https://github.com/OctoCat/Hello-World',
};

describe('GitCode Intelligence App', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedFetchLiveness.mockResolvedValue({
      status: 'ok',
      service: 'GitCode Intelligence',
      environment: 'test',
      timestamp: '2026-12-23T10:00:00Z',
    });
    mockedFetchReadiness.mockResolvedValue({
      status: 'ready',
      database: 'connected',
      timestamp: '2026-12-23T10:00:00Z',
    });
    mockedFetchRepositoryGraph.mockResolvedValue({
      repository_id: sampleRepo.id,
      run: null,
      nodes: [],
      edges: [],
      total_nodes: 0,
      total_edges: 0,
      node_type_counts: {},
      relationship_type_counts: {},
    });
    mockedFetchRepositorySymbols.mockResolvedValue({ items: [], total: 0 });
  });

  it('shows loading state initially, then connected status and empty list', async () => {
    let resolveRepos!: (val: { items: Repository[]; total: number }) => void;
    mockedFetchRepositories.mockReturnValue(
      new Promise((resolve) => {
        resolveRepos = resolve;
      })
    );

    render(<App />);
    expect(screen.getByLabelText('Loading repositories')).toBeInTheDocument();

    resolveRepos({ items: [], total: 0 });

    expect(await screen.findByText('Connected')).toBeInTheDocument();
    expect(await screen.findByText('Ready')).toBeInTheDocument();
    expect(await screen.findByText('No repositories registered yet')).toBeInTheDocument();
  });

  it('displays server-down and database-unavailable states', async () => {
    mockedFetchLiveness.mockRejectedValue(
      new ApiError('Unable to reach the backend API.', 'NETWORK_ERROR', 0)
    );
    mockedFetchReadiness.mockResolvedValue({
      status: 'not_ready',
      database: 'unavailable',
      timestamp: '2026-12-23T10:00:00Z',
    });
    mockedFetchRepositories.mockRejectedValue(
      new ApiError('The database is currently unavailable.', 'DATABASE_UNAVAILABLE', 503)
    );

    render(<App />);

    expect(await screen.findByText('Unreachable')).toBeInTheDocument();
    expect(await screen.findByText('Not Ready')).toBeInTheDocument();
    expect(await screen.findByText('Could not load repositories')).toBeInTheDocument();
  });

  it('registers a repository and reloads the list on success', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories
      .mockResolvedValueOnce({ items: [], total: 0 })
      .mockResolvedValueOnce({ items: [sampleRepo], total: 1 });
    mockedCreateRepository.mockResolvedValue(sampleRepo);

    render(<App />);
    await screen.findByText('No repositories registered yet');

    await user.type(
      screen.getByLabelText(/GitHub Repository URL/i),
      'https://github.com/OctoCat/Hello-World'
    );
    await user.click(screen.getByRole('button', { name: /Register Repository/i }));

    await waitFor(() => {
      expect(mockedCreateRepository).toHaveBeenCalledWith({
        url: 'https://github.com/OctoCat/Hello-World',
      });
    });

    expect(
      await screen.findByText('Registered OctoCat/Hello-World (github).')
    ).toBeInTheDocument();
    expect(await screen.findByText('Hello-World')).toBeInTheDocument();
  });

  it('displays duplicate (409) error returned by the API', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedCreateRepository.mockRejectedValue(
      new ApiError('This repository is already registered.', 'DUPLICATE_REPOSITORY', 409)
    );

    render(<App />);
    await screen.findByText('Hello-World');

    await user.type(
      screen.getByLabelText(/GitHub Repository URL/i),
      'https://github.com/octocat/hello-world.git'
    );
    await user.click(screen.getByRole('button', { name: /Register Repository/i }));

    expect(
      await screen.findByText('This repository is already registered.')
    ).toBeInTheDocument();
  });

  it('shows validation error for non-GitHub or HTTP URLs without calling the API', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories.mockResolvedValue({ items: [], total: 0 });

    render(<App />);
    await screen.findByText('No repositories registered yet');

    await user.type(
      screen.getByLabelText(/GitHub Repository URL/i),
      'http://gitlab.com/acme/repo'
    );
    await user.click(screen.getByRole('button', { name: /Register Repository/i }));

    expect(
      await screen.findByText('Only https:// GitHub repository URLs are accepted.')
    ).toBeInTheDocument();
    expect(mockedCreateRepository).not.toHaveBeenCalled();
  });

  it('fetches and displays public GitHub metadata from the inspector form', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories.mockResolvedValue({ items: [], total: 0 });
    mockedFetchGitHubMetadata.mockResolvedValue(sampleMetadata);

    render(<App />);
    await screen.findByText('No repositories registered yet');

    await user.type(
      screen.getByLabelText(/Public GitHub URL to Inspect/i),
      'https://github.com/OctoCat/Hello-World'
    );
    await user.click(screen.getByRole('button', { name: /Fetch Metadata/i }));

    await waitFor(() => {
      expect(mockedFetchGitHubMetadata).toHaveBeenCalledWith(
        'https://github.com/OctoCat/Hello-World'
      );
    });

    expect(
      await screen.findByText('My first repository on GitHub!')
    ).toBeInTheDocument();
    expect(await screen.findByText('TypeScript')).toBeInTheDocument();
    expect(await screen.findByText('2,540')).toBeInTheDocument();
    expect(await screen.findByText('1,820')).toBeInTheDocument();
    expect(await screen.findByText('main')).toBeInTheDocument();
  });

  it('inspects a registered repository row and displays error for private/deleted repos', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedFetchGitHubMetadata.mockRejectedValue(
      new ApiError('GitHub repository not found, deleted, or is private.', 'NOT_FOUND', 404)
    );

    render(<App />);
    await screen.findByText('Hello-World');

    await user.click(screen.getByRole('button', { name: /^Inspect$/i }));

    await waitFor(() => {
      expect(mockedFetchGitHubMetadata).toHaveBeenCalledWith(
        'https://github.com/OctoCat/Hello-World'
      );
    });

    expect(
      await screen.findByText('GitHub repository not found, deleted, or is private.')
    ).toBeInTheDocument();
  });

  it('runs repository intelligence analysis and renders overview, languages, tech, files, and dependencies', async () => {
    const user = userEvent.setup();
    const mockAnalysis: RepositoryAnalysis = {
      id: '22222222-2222-2222-2222-222222222222',
      repository_id: sampleRepo.id,
      status: 'completed',
      error_message: null,
      visibility: 'public',
      description: 'Intelligence platform repo',
      primary_language: 'TypeScript',
      default_branch: 'main',
      stars: 42,
      forks: 7,
      watchers: 42,
      open_issues_count: 1,
      size_kb: 256,
      license_name: 'MIT',
      topics: ['react', 'fastapi'],
      repo_created_at: '2025-01-01T00:00:00Z',
      repo_updated_at: '2026-12-20T00:00:00Z',
      total_files: 2,
      total_folders: 1,
      truncated_tree: false,
      is_partial: false,
      limitations: [],
      readme_summary: {
        has_readme: true,
        project_title: 'Hello World',
        project_purpose: 'Demonstrates repository intelligence.',
        problem_statement: null,
        main_features: ['AST inspection'],
        installation_instructions: null,
        technologies_mentioned: [],
        usage_information: null,
        architecture_information: null,
        extracted_facts: ['README title: Hello World'],
        inferred_observations: [],
      },
      architecture_summary: {
        project_overview: 'Demonstrates repository intelligence.',
        problem_statement: null,
        important_files: ['package.json'],
        build_and_deployment: ['Dockerfile'],
        source_insights_count: 1,
        detected_facts: ['Analyzed 2 file(s) across 1 folder(s).'],
        inferred_observations: ['Containerized deployment/development support is configured via Docker.'],
        analysis_limitations: [],
      },
      started_at: '2026-12-23T12:00:00Z',
      completed_at: '2026-12-23T12:00:02Z',
      created_at: '2026-12-23T12:00:00Z',
      updated_at: '2026-12-23T12:00:02Z',
    };

    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockResolvedValue(mockAnalysis);
    mockedFetchAnalysisFiles.mockResolvedValue({
      items: [
        {
          id: 'f1',
          path: 'src',
          name: 'src',
          node_type: 'tree',
          extension: null,
          size_bytes: null,
          category: 'other',
          is_important: false,
          skipped_reason: null,
        },
        {
          id: 'f2',
          path: 'src/index.ts',
          name: 'index.ts',
          node_type: 'blob',
          extension: '.ts',
          size_bytes: 120,
          category: 'source',
          is_important: true,
          skipped_reason: null,
        },
      ],
      total: 2,
    });
    mockedFetchAnalysisLanguages.mockResolvedValue({
      items: [{ id: 'l1', name: 'TypeScript', bytes_count: 1200, percentage: 100, file_count: 1 }],
      total: 1,
    });
    mockedFetchAnalysisTechnologies.mockResolvedValue({
      items: [
        {
          id: 't1',
          name: 'React',
          category: 'Frontend Framework',
          evidence_file: 'package.json',
          detection_method: "npm dependency 'react'",
          confidence: 'high',
        },
      ],
      total: 1,
    });
    mockedFetchAnalysisDependencies.mockResolvedValue({
      items: [
        {
          id: 'd1',
          name: 'react',
          version_requirement: '^18.3.1',
          scope: 'production',
          ecosystem: 'npm',
          source_manifest: 'package.json',
        },
      ],
      total: 1,
    });
    mockedFetchAnalysisInsights.mockResolvedValue({ items: [], total: 0 });
    mockedFetchAnalysisHistory.mockResolvedValue({ items: [], total: 0 });
    mockedFetchRepositoryChanges.mockResolvedValue({ items: [], total: 0 });
    mockedFetchAIStatus.mockResolvedValue({
      ai_enabled: false,
      configured: false,
      provider: 'gemini',
      llm_model: 'gemini-3.5-flash-lite',
      embedding_provider: 'gemini',
      embedding_model: 'gemini-embedding-001',
      embedding_dimensions: 768,
      message: 'AI assistant is disabled (AI_ENABLED=false).',
    });
    mockedFetchKnowledgeIndexStatus.mockResolvedValue({
      repository_id: sampleRepo.id,
      status: 'not_indexed',
      embedding_provider: null,
      embedding_model: null,
      chunk_count: 0,
      embedded_chunk_count: 0,
      reused_chunks_count: 0,
      pgvector_available: false,
      error_message: null,
      last_indexed_at: null,
    });
    mockedFetchConversations.mockResolvedValue({ items: [], total: 0 });

    render(<App />);
    await screen.findByText('Hello-World');

    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));

    expect(await screen.findByText('Intelligence platform repo')).toBeInTheDocument();
    expect(screen.getByText('completed')).toBeInTheDocument();

    // Language chart tab
    await user.click(screen.getByRole('button', { name: /Languages \(1\)/i }));
    expect(screen.getByLabelText('Language distribution chart')).toBeInTheDocument();
    expect(screen.getByText('100.00%')).toBeInTheDocument();

    // Technologies tab
    await user.click(screen.getByRole('button', { name: /Technologies \(1\)/i }));
    expect(screen.getByText('React')).toBeInTheDocument();

    // Files tab
    await user.click(screen.getByRole('button', { name: /Files \(2\)/i }));
    expect(screen.getByText('index.ts')).toBeInTheDocument();

    // Dependencies tab
    await user.click(screen.getByRole('button', { name: /Dependencies \(1\)/i }));
    expect(screen.getByText('react')).toBeInTheDocument();
    expect(screen.getByText('^18.3.1')).toBeInTheDocument();
  });

  it('displays analysis error state when analyze endpoint fails', async () => {
    const user = userEvent.setup();
    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockRejectedValue(
      new ApiError('GitHub public API rate limit exceeded.', 'RATE_LIMIT_EXCEEDED', 429)
    );

    render(<App />);
    await screen.findByText('Hello-World');

    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));

    expect(await screen.findByText('Analysis Error')).toBeInTheDocument();
    expect(
      await screen.findByText('GitHub public API rate limit exceeded.')
    ).toBeInTheDocument();
  });

  it('runs incremental analysis and filters detected file changes', async () => {
    const user = userEvent.setup();
    const mockRun: IncrementalAnalysisRun = {
      id: 'run-1',
      repository_id: sampleRepo.id,
      snapshot_id: 'snap-2',
      previous_snapshot_id: 'snap-1',
      status: 'completed',
      added_count: 1,
      modified_count: 1,
      deleted_count: 0,
      unchanged_count: 1,
      renamed_count: 0,
      reused_files_count: 1,
      reanalyzed_files_count: 2,
      manifests_changed: false,
      is_partial: false,
      error_message: null,
      started_at: '2026-12-24T10:00:00Z',
      completed_at: '2026-12-24T10:00:02Z',
      created_at: '2026-12-24T10:00:00Z',
    };
    const mockHistory: AnalysisHistoryItem[] = [
      {
        run: mockRun,
        snapshot: {
          id: 'snap-2',
          repository_id: sampleRepo.id,
          commit_sha: 'abcdef1234567890',
          branch_name: 'main',
          file_count: 3,
          status: 'completed',
          analysis_version: '3.0.0',
          is_partial: false,
          truncated_tree: false,
          created_at: '2026-12-24T10:00:02Z',
        },
        previous_snapshot: null,
      },
    ];
    const mockChanges: FileChange[] = [
      {
        id: 'c1',
        run_id: 'run-1',
        repository_id: sampleRepo.id,
        file_path: 'src/new_file.py',
        previous_path: null,
        change_type: 'ADDED',
        is_renamed: false,
        old_sha256: null,
        new_sha256: 'hash1',
        affected_components: ['source_insights'],
        created_at: '2026-12-24T10:00:02Z',
      },
      {
        id: 'c2',
        run_id: 'run-1',
        repository_id: sampleRepo.id,
        file_path: 'src/changed.py',
        previous_path: null,
        change_type: 'MODIFIED',
        is_renamed: false,
        old_sha256: 'old',
        new_sha256: 'new',
        affected_components: ['source_insights'],
        created_at: '2026-12-24T10:00:02Z',
      },
    ];

    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockRejectedValue(new ApiError('Not run yet', 'NOT_FOUND', 404));
    mockedTriggerIncrementalAnalysis.mockResolvedValue(mockRun);
    mockedFetchAnalysisHistory.mockResolvedValue({ items: mockHistory, total: 1 });
    mockedFetchRepositoryChanges.mockResolvedValue({ items: mockChanges, total: 2 });

    render(<App />);
    await screen.findByText('Hello-World');

    // Select repository via Analyze button so IncrementalPanel appears
    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));
    await screen.findByText(/Incremental Intelligence & Snapshot Diff/i);

    await user.click(screen.getByRole('button', { name: /Create Initial Snapshot/i }));

    expect(await screen.findByText('abcdef123456')).toBeInTheDocument();
    expect(await screen.findByText('src/new_file.py')).toBeInTheDocument();
    expect(await screen.findByText('src/changed.py')).toBeInTheDocument();

    // Filter to Added only
    await user.click(screen.getByRole('button', { name: /Added \(1\)/i }));
    expect(screen.getByText('src/new_file.py')).toBeInTheDocument();
    expect(screen.queryByText('src/changed.py')).not.toBeInTheDocument();
  });

  it('builds AI knowledge index and sends a RAG chat question with source citations', async () => {
    const user = userEvent.setup();
    const aiReady: AIStatusResponse = {
      ai_enabled: true,
      configured: true,
      provider: 'gemini',
      llm_model: 'gemini-3.5-flash-lite',
      embedding_provider: 'gemini',
      embedding_model: 'gemini-embedding-001',
      embedding_dimensions: 768,
      message: 'AI assistant ready (gemini: gemini-3.5-flash-lite).',
    };
    const indexReady: KnowledgeIndexStatus = {
      id: 'idx-1',
      repository_id: sampleRepo.id,
      status: 'ready',
      embedding_provider: 'gemini',
      embedding_model: 'gemini-embedding-001',
      chunk_count: 4,
      embedded_chunk_count: 4,
      reused_chunks_count: 0,
      pgvector_available: true,
      error_message: null,
      last_indexed_at: '2026-12-24T11:30:00Z',
    };
    const chatRes: ChatResponse = {
      conversation: {
        id: 'conv-1',
        repository_id: sampleRepo.id,
        title: 'What is the purpose of this repository?',
        created_at: '2026-12-24T11:31:00Z',
        updated_at: '2026-12-24T11:31:00Z',
      },
      user_message: {
        id: 'm1',
        conversation_id: 'conv-1',
        repository_id: sampleRepo.id,
        role: 'user',
        content: 'What is the purpose of this repository?',
        sources: [],
        retrieval_mode: null,
        model_name: null,
        created_at: '2026-12-24T11:31:00Z',
      },
      assistant_message: {
        id: 'm2',
        conversation_id: 'conv-1',
        repository_id: sampleRepo.id,
        role: 'assistant',
        content: 'It provides repository intelligence based on README.md:L1-L10.',
        sources: [
          {
            file_path: 'README.md',
            line_start: 1,
            line_end: 10,
            symbol_name: null,
            heading: 'Overview',
            language: 'Markdown',
            score: 2.5,
          },
        ],
        retrieval_mode: 'hybrid_vector_and_keyword',
        model_name: 'gemini-3.5-flash-lite',
        created_at: '2026-12-24T11:31:01Z',
      },
    };

    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockRejectedValue(new ApiError('Not run yet', 'NOT_FOUND', 404));
    mockedFetchAIStatus.mockResolvedValue(aiReady);
    mockedFetchKnowledgeIndexStatus.mockResolvedValue({
      repository_id: sampleRepo.id,
      status: 'not_indexed',
      embedding_provider: null,
      embedding_model: null,
      chunk_count: 0,
      embedded_chunk_count: 0,
      reused_chunks_count: 0,
      pgvector_available: false,
      error_message: null,
      last_indexed_at: null,
    });
    mockedBuildKnowledgeIndex.mockResolvedValue(indexReady);
    mockedFetchConversations
      .mockResolvedValueOnce({ items: [], total: 0 })
      .mockResolvedValueOnce({ items: [chatRes.conversation], total: 1 });
    mockedSendRepositoryChat.mockResolvedValue(chatRes);

    render(<App />);
    await screen.findByText('Hello-World');

    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));
    await screen.findByText(/AI Repository Assistant \(RAG\)/i);

    await user.click(screen.getByRole('button', { name: /Build AI Index/i }));
    expect(await screen.findByText('ready')).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/Ask AI about repository/i),
      'What is the purpose of this repository?'
    );
    await user.click(screen.getByRole('button', { name: /^Ask$/i }));

    expect(
      await screen.findByText(/It provides repository intelligence based on README\.md:L1-L10\./i)
    ).toBeInTheDocument();
    expect((await screen.findAllByText(/README\.md:L1-L10/i)).length).toBeGreaterThanOrEqual(2);
  });

  it('displays partial embedding progress, failed/pending counts, and Resume Indexing button on rate limit', async () => {
    const user = userEvent.setup();
    const partialIndex: KnowledgeIndexStatus = {
      id: 'idx-partial',
      repository_id: sampleRepo.id,
      status: 'partial',
      embedding_provider: 'gemini',
      embedding_model: 'gemini-embedding-001',
      chunk_count: 10,
      embedded_chunk_count: 4,
      pending_chunk_count: 4,
      processing_chunk_count: 0,
      failed_chunk_count: 2,
      reused_chunks_count: 0,
      pgvector_available: true,
      error_message: 'Gemini API rate limit or quota exceeded. Please wait and resume indexing.',
      last_indexed_at: '2026-12-24T12:00:00Z',
    };

    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockRejectedValue(new ApiError('Not run yet', 'NOT_FOUND', 404));
    mockedFetchAIStatus.mockResolvedValue({
      ai_enabled: true,
      configured: true,
      provider: 'gemini',
      llm_model: 'gemini-3.5-flash-lite',
      embedding_provider: 'gemini',
      embedding_model: 'gemini-embedding-001',
      embedding_dimensions: 768,
      message: 'AI assistant ready.',
    });
    mockedFetchKnowledgeIndexStatus.mockResolvedValue(partialIndex);
    mockedFetchConversations.mockResolvedValue({ items: [], total: 0 });

    render(<App />);
    await screen.findByText('Hello-World');
    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));

    expect(await screen.findByText('partial')).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '40');
    expect(screen.getByText('Completed: 4')).toBeInTheDocument();
    expect(screen.getByText('Pending: 4')).toBeInTheDocument();
    expect(screen.getByText('Failed: 2')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Resume Indexing/i })
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Gemini API rate limit or quota exceeded/i)
    ).toBeInTheDocument();
  });

  it('builds and renders the Code Intelligence Graph, symbols, and impact analysis', async () => {
    const user = userEvent.setup();
    const graphRun = {
      id: 'gr-1',
      repository_id: sampleRepo.id,
      snapshot_id: null,
      status: 'completed',
      node_count: 2,
      edge_count: 1,
      symbol_count: 1,
      reused_files_count: 0,
      reanalyzed_files_count: 2,
      is_partial: false,
      error_message: null,
      started_at: '2026-12-26T10:00:00Z',
      completed_at: '2026-12-26T10:00:02Z',
      created_at: '2026-12-26T10:00:00Z',
    };
    mockedFetchRepositories.mockResolvedValue({ items: [sampleRepo], total: 1 });
    mockedAnalyzeRepository.mockRejectedValue(new ApiError('Not run yet', 'NOT_FOUND', 404));
    mockedBuildRepositoryGraph.mockResolvedValue(graphRun);
    mockedFetchRepositoryGraph.mockResolvedValue({
      repository_id: sampleRepo.id,
      run: graphRun,
      nodes: [
        {
          id: 'n1',
          repository_id: sampleRepo.id,
          snapshot_id: null,
          node_key: 'file:app/models.py',
          node_type: 'file',
          label: 'models.py',
          qualified_name: 'app/models.py',
          file_path: 'app/models.py',
          line_start: null,
          line_end: null,
          language: 'Python',
          metadata_json: {},
          updated_at: '2026-12-26T10:00:02Z',
        },
        {
          id: 'n2',
          repository_id: sampleRepo.id,
          snapshot_id: null,
          node_key: 'file:app/service.py',
          node_type: 'file',
          label: 'service.py',
          qualified_name: 'app/service.py',
          file_path: 'app/service.py',
          line_start: null,
          line_end: null,
          language: 'Python',
          metadata_json: {},
          updated_at: '2026-12-26T10:00:02Z',
        },
      ],
      edges: [
        {
          id: 'e1',
          repository_id: sampleRepo.id,
          source_node_key: 'file:app/service.py',
          target_node_key: 'file:app/models.py',
          relationship_type: 'IMPORTS',
          source_file: 'app/service.py',
          line_number: 1,
          detection_method: 'python_ast_import_from',
          confidence: 'detected',
          evidence: 'from app.models import Repo',
          updated_at: '2026-12-26T10:00:02Z',
        },
      ],
      total_nodes: 2,
      total_edges: 1,
      node_type_counts: { file: 2 },
      relationship_type_counts: { IMPORTS: 1 },
    });
    mockedFetchRepositorySymbols.mockResolvedValue({
      items: [
        {
          id: 's1',
          repository_id: sampleRepo.id,
          file_path: 'app/models.py',
          name: 'Repo',
          qualified_name: 'app.models.Repo',
          symbol_type: 'database_model',
          language: 'Python',
          line_start: 5,
          line_end: 10,
          parent_symbol: null,
          metadata_json: { tablename: 'repos' },
          updated_at: '2026-12-26T10:00:02Z',
        },
      ],
      total: 1,
    });
    mockedFetchRepositoryImpact.mockResolvedValue({
      repository_id: sampleRepo.id,
      target_query: 'app/models.py',
      seed_nodes: ['file:app/models.py'],
      direct_impacts: [
        {
          node_key: 'file:app/service.py',
          node_type: 'file',
          label: 'service.py',
          file_path: 'app/service.py',
          line_start: null,
          impact_kind: 'direct',
          distance: 1,
          relationship_path: ['file:app/models.py', 'IMPORTS -> file:app/service.py'],
          confidence: 'detected',
          evidence: 'from app.models import Repo',
        },
      ],
      transitive_impacts: [],
      affected_endpoints: [],
      affected_models: [],
      disclaimer:
        'Impact results are based on static dependency graph evidence and indicate potentially affected components, not confirmed runtime failures.',
    });

    render(<App />);
    await screen.findByText('Hello-World');
    await user.click(screen.getByRole('button', { name: /^Analyze$/i }));

    expect(await screen.findByText('Code Intelligence Graph')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Update Graph/i }));
    expect(mockedBuildRepositoryGraph).toHaveBeenCalledWith(sampleRepo.id, false);
    expect(await screen.findByText(/models\.py \(file\)/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^Symbols$/i }));
    expect(await screen.findByText('Repo')).toBeInTheDocument();
    expect(screen.getByText('database_model')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Impact Analysis/i }));
    await user.type(screen.getByLabelText(/Impact analysis target/i), 'app/models.py');
    await user.click(screen.getByRole('button', { name: /Analyze Impact/i }));

    expect(await screen.findByText(/direct \(d=1\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/service\.py/i).length).toBeGreaterThanOrEqual(1);
  });
});
