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

export type ChangeType = 'ADDED' | 'MODIFIED' | 'DELETED' | 'UNCHANGED';

export interface RepositorySnapshot {
  id: string;
  repository_id: string;
  commit_sha: string | null;
  branch_name: string;
  file_count: number;
  status: string;
  analysis_version: string;
  is_partial: boolean;
  truncated_tree: boolean;
  created_at: string;
}

export interface IncrementalAnalysisRun {
  id: string;
  repository_id: string;
  snapshot_id: string | null;
  previous_snapshot_id: string | null;
  status: string;
  added_count: number;
  modified_count: number;
  deleted_count: number;
  unchanged_count: number;
  renamed_count: number;
  reused_files_count: number;
  reanalyzed_files_count: number;
  manifests_changed: boolean;
  is_partial: boolean;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface FileChange {
  id: string;
  run_id: string;
  repository_id: string;
  file_path: string;
  previous_path: string | null;
  change_type: ChangeType;
  is_renamed: boolean;
  old_sha256: string | null;
  new_sha256: string | null;
  affected_components: string[];
  created_at: string;
}

export interface AnalysisHistoryItem {
  run: IncrementalAnalysisRun;
  snapshot: RepositorySnapshot | null;
  previous_snapshot: RepositorySnapshot | null;
}

export interface AIStatusResponse {
  ai_enabled: boolean;
  configured: boolean;
  provider: string;
  llm_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
  message: string;
}

export interface KnowledgeIndexStatus {
  id?: string;
  repository_id: string;
  status: string;
  embedding_provider: string | null;
  embedding_model: string | null;
  chunk_count: number;
  embedded_chunk_count: number;
  pending_chunk_count?: number;
  processing_chunk_count?: number;
  failed_chunk_count?: number;
  reused_chunks_count: number;
  pgvector_available: boolean;
  error_message: string | null;
  last_indexed_at: string | null;
}

export interface SourceReference {
  file_path: string;
  line_start: number;
  line_end: number;
  symbol_name: string | null;
  heading: string | null;
  language: string;
  score: number;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  repository_id: string;
  role: 'user' | 'assistant';
  content: string;
  sources: SourceReference[];
  retrieval_mode: string | null;
  model_name: string | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  repository_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatResponse {
  conversation: Conversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export interface GraphAnalysisRun {
  id: string;
  repository_id: string;
  snapshot_id: string | null;
  status: string;
  node_count: number;
  edge_count: number;
  symbol_count: number;
  reused_files_count: number;
  reanalyzed_files_count: number;
  is_partial: boolean;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface GraphNodeItem {
  id: string;
  repository_id: string;
  snapshot_id: string | null;
  node_key: string;
  node_type: string;
  label: string;
  qualified_name: string | null;
  file_path: string | null;
  line_start: number | null;
  line_end: number | null;
  language: string | null;
  metadata_json: Record<string, unknown>;
  updated_at: string;
}

export interface GraphEdgeItem {
  id: string;
  repository_id: string;
  source_node_key: string;
  target_node_key: string;
  relationship_type: string;
  source_file: string | null;
  line_number: number | null;
  detection_method: string;
  confidence: string;
  evidence: string;
  updated_at: string;
}

export interface GraphOverviewResponse {
  repository_id: string;
  run: GraphAnalysisRun | null;
  nodes: GraphNodeItem[];
  edges: GraphEdgeItem[];
  total_nodes: number;
  total_edges: number;
  node_type_counts: Record<string, number>;
  relationship_type_counts: Record<string, number>;
}

export interface CodeSymbolItem {
  id: string;
  repository_id: string;
  file_path: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  language: string;
  line_start: number;
  line_end: number;
  parent_symbol: string | null;
  metadata_json: Record<string, unknown>;
  updated_at: string;
}

export interface ImpactedComponent {
  node_key: string;
  node_type: string;
  label: string;
  file_path: string | null;
  line_start: number | null;
  impact_kind: string;
  distance: number;
  relationship_path: string[];
  confidence: string;
  evidence: string;
}

export interface ImpactAnalysisResponse {
  repository_id: string;
  target_query: string;
  seed_nodes: string[];
  direct_impacts: ImpactedComponent[];
  transitive_impacts: ImpactedComponent[];
  affected_endpoints: ImpactedComponent[];
  affected_models: ImpactedComponent[];
  disclaimer: string;
}
