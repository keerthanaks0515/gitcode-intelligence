export interface LivenessResponse {
  status: 'ok';
  service: string;
  environment: string;
  timestamp: string;
}

export interface ReadinessResponse {
  status: 'ready' | 'not_ready';
  database: 'connected' | 'unavailable';
  timestamp: string;
}

export interface Repository {
  id: string;
  url: string;
  normalized_url: string;
  provider: string;
  owner: string;
  name: string;
  created_at: string;
}

export interface RepositoryCreatePayload {
  url: string;
}

export interface RepositoryListResponse {
  items: Repository[];
  total: number;
}

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
  };
}

export interface GitHubRepositoryMetadata {
  name: string;
  owner: string;
  description: string | null;
  primary_language: string | null;
  stars: number;
  forks: number;
  default_branch: string;
  created_at: string;
  updated_at: string;
  html_url: string;
}

export type AnalysisStatusType =
  | 'not_started'
  | 'pending'
  | 'running'
  | 'completed'
  | 'partially_completed'
  | 'failed';

export interface AnalysisStatusResponse {
  analysis_id: string | null;
  repository_id: string;
  status: AnalysisStatusType;
  is_partial: boolean;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface ReadmeSummary {
  has_readme: boolean;
  project_title: string | null;
  project_purpose: string | null;
  problem_statement: string | null;
  main_features: string[];
  installation_instructions: string | null;
  technologies_mentioned: string[];
  usage_information: string | null;
  architecture_information: string | null;
  extracted_facts: string[];
  inferred_observations: string[];
}

export interface ArchitectureSummary {
  project_overview: string;
  problem_statement: string | null;
  important_files: string[];
  build_and_deployment: string[];
  source_insights_count: number;
  detected_facts: string[];
  inferred_observations: string[];
  analysis_limitations: string[];
}

export interface RepositoryAnalysis {
  id: string;
  repository_id: string;
  status: AnalysisStatusType;
  error_message: string | null;
  visibility: string | null;
  description: string | null;
  primary_language: string | null;
  default_branch: string | null;
  stars: number;
  forks: number;
  watchers: number;
  open_issues_count: number;
  size_kb: number;
  license_name: string | null;
  topics: string[];
  repo_created_at: string | null;
  repo_updated_at: string | null;
  total_files: number;
  total_folders: number;
  truncated_tree: boolean;
  is_partial: boolean;
  limitations: string[];
  readme_summary: ReadmeSummary | null;
  architecture_summary: ArchitectureSummary | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RepositoryFile {
  id: string;
  path: string;
  name: string;
  node_type: 'blob' | 'tree';
  extension: string | null;
  size_bytes: number | null;
  category: string;
  is_important: boolean;
  skipped_reason: string | null;
}

export interface RepositoryLanguage {
  id: string;
  name: string;
  bytes_count: number;
  percentage: number;
  file_count: number;
}

export interface RepositoryTechnology {
  id: string;
  name: string;
  category: string;
  evidence_file: string;
  detection_method: string;
  confidence: string;
}

export interface RepositoryDependency {
  id: string;
  name: string;
  version_requirement: string | null;
  scope: string;
  ecosystem: string;
  source_manifest: string;
}

export interface RepositoryInsight {
  id: string;
  file_path: string;
  language: string;
  imports: string[];
  classes: string[];
  functions: string[];
  methods: string[];
  entry_points: string[];
  constructs: string[];
  relationships: string[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
}
