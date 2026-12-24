import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import * as api from '../lib/api';
import { ApiError } from '../lib/api';
import type {
  GitHubRepositoryMetadata,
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
});
