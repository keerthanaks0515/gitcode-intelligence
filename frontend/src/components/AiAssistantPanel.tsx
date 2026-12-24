import { useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Bot,
  Database,
  FileCode2,
  Loader2,
  MessageSquarePlus,
  RefreshCw,
  Send,
  Sparkles,
} from 'lucide-react';
import type {
  AIStatusResponse,
  ChatMessage,
  Conversation,
  KnowledgeIndexStatus,
  Repository,
} from '../types/api';
import { StatusBadge, type BadgeTone } from './StatusBadge';

export interface AiBundleState {
  loading: boolean;
  indexing: boolean;
  sending: boolean;
  error: string | null;
  aiStatus: AIStatusResponse | null;
  indexStatus: KnowledgeIndexStatus | null;
  conversations: Conversation[];
  activeConversationId: string | null;
  messages: ChatMessage[];
}

interface AiAssistantPanelProps {
  repository: Repository | null;
  state: AiBundleState;
  onBuildIndex: (repository: Repository, force?: boolean) => void;
  onSelectConversation: (conversationId: string | null) => void;
  onSendQuestion: (repository: Repository, question: string) => void;
}

function indexTone(status: string | undefined): BadgeTone {
  switch (status) {
    case 'ready':
      return 'success';
    case 'partial':
    case 'keyword_only':
      return 'warning';
    case 'indexing':
      return 'info';
    case 'failed':
      return 'danger';
    default:
      return 'neutral';
  }
}

export function AiAssistantPanel({
  repository,
  state,
  onBuildIndex,
  onSelectConversation,
  onSendQuestion,
}: AiAssistantPanelProps) {
  const [question, setQuestion] = useState('');

  if (!repository) {
    return null;
  }

  const aiConfigured = Boolean(state.aiStatus?.configured);
  const indexStatus = state.indexStatus;
  const pendingCount = indexStatus?.pending_chunk_count ?? 0;
  const processingCount = indexStatus?.processing_chunk_count ?? 0;
  const failedCount = indexStatus?.failed_chunk_count ?? 0;
  const hasIncomplete = pendingCount > 0 || failedCount > 0;
  const progressPct =
    indexStatus && indexStatus.chunk_count > 0
      ? Math.round((indexStatus.embedded_chunk_count / indexStatus.chunk_count) * 100)
      : 0;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!repository) return;
    const trimmed = question.trim();
    if (!trimmed) return;
    setQuestion('');
    onSendQuestion(repository, trimmed);
  }

  return (
    <section
      aria-labelledby="ai-assistant-heading"
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-lg shadow-slate-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2
              id="ai-assistant-heading"
              className="flex items-center gap-2 text-base font-semibold text-slate-100"
            >
              <Sparkles className="h-4 w-4 text-sky-400" />
              AI Repository Assistant (RAG)
            </h2>
            <StatusBadge tone={indexTone(indexStatus?.status)}>
              {state.indexing ? 'indexing' : indexStatus?.status ?? 'not_indexed'}
            </StatusBadge>
            {aiConfigured ? (
              <StatusBadge tone="success">
                {state.aiStatus?.provider}: {state.aiStatus?.llm_model}
              </StatusBadge>
            ) : (
              <StatusBadge tone="warning">AI Not Configured</StatusBadge>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Grounded Q&amp;A over semantic code chunks, documentation, dependencies, and
            static repository intelligence.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={state.indexing || state.loading}
            onClick={() => onBuildIndex(repository, false)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {state.indexing ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Indexing...
              </>
            ) : (
              <>
                <Database className="h-3.5 w-3.5" />
                {hasIncomplete
                  ? 'Resume Indexing'
                  : indexStatus && indexStatus.chunk_count > 0
                    ? 'Refresh AI Index'
                    : 'Build AI Index'}
              </>
            )}
          </button>
          {indexStatus && indexStatus.chunk_count > 0 && (
            <button
              type="button"
              disabled={state.indexing || state.loading}
              onClick={() => onBuildIndex(repository, true)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-slate-600 disabled:opacity-60"
              title="Force full re-chunking and re-embedding"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Rebuild
            </button>
          )}
        </div>
      </div>

      {/* Configuration Notice when AI_ENABLED=false or GEMINI_API_KEY missing */}
      {state.aiStatus && !state.aiStatus.configured && (
        <div
          role="status"
          className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200"
        >
          <strong>Configuration Required:</strong> {state.aiStatus.message} You can still
          build the keyword-searchable chunk index now.
        </div>
      )}

      {/* Knowledge Index Progress & Chunk Status Counts */}
      {indexStatus && indexStatus.chunk_count > 0 && (
        <div className="mt-4 space-y-2.5 rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-3">
          <div className="flex items-center justify-between text-xs text-slate-300">
            <span>
              Embedding Progress:{' '}
              <strong className="text-slate-100">
                {indexStatus.embedded_chunk_count} / {indexStatus.chunk_count}
              </strong>{' '}
              ({progressPct}%)
            </span>
            {hasIncomplete && (
              <span className="text-[11px] text-amber-300">
                Completed embeddings are saved — click Resume Indexing to continue.
              </span>
            )}
          </div>
          <div
            role="progressbar"
            aria-valuenow={progressPct}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-2 w-full overflow-hidden rounded-full bg-slate-800"
          >
            <div
              style={{ width: `${progressPct}%` }}
              className={`h-full transition-all ${
                indexStatus.status === 'ready' ? 'bg-emerald-500' : 'bg-amber-500'
              }`}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-300">
            <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-200">
              Completed: {indexStatus.embedded_chunk_count}
            </span>
            <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5">
              Pending: {pendingCount}
            </span>
            <span className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-sky-200">
              Processing: {processingCount}
            </span>
            <span className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-rose-200">
              Failed: {failedCount}
            </span>
            <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5">
              Reused: {indexStatus.reused_chunks_count}
            </span>
          </div>
          {indexStatus.error_message && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded border border-amber-500/30 bg-amber-500/10 p-2 text-[11px] text-amber-200"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>{indexStatus.error_message}</span>
            </div>
          )}
        </div>
      )}

      {state.error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{state.error}</span>
        </div>
      )}

      {/* Conversation Layout */}
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Sidebar: Per-repository conversations */}
        <div className="rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-3 lg:col-span-4">
          <div className="flex items-center justify-between gap-2 pb-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Conversations ({state.conversations.length})
            </span>
            <button
              type="button"
              onClick={() => onSelectConversation(null)}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-sky-300 hover:border-sky-500/50"
            >
              <MessageSquarePlus className="h-3 w-3" />
              New Chat
            </button>
          </div>
          <div className="max-h-64 space-y-1.5 overflow-y-auto">
            {state.conversations.length === 0 ? (
              <p className="py-4 text-center text-[11px] text-slate-500">
                No conversations yet for {repository.name}.
              </p>
            ) : (
              state.conversations.map((conv) => (
                <button
                  key={conv.id}
                  type="button"
                  onClick={() => onSelectConversation(conv.id)}
                  className={`block w-full truncate rounded border px-2.5 py-2 text-left text-xs transition ${
                    state.activeConversationId === conv.id
                      ? 'border-sky-500/50 bg-sky-500/15 text-sky-100'
                      : 'border-slate-800 bg-slate-950/40 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  {conv.title}
                </button>
              ))
            )}
          </div>
        </div>

        {/* Chat Thread & Prompt Box */}
        <div className="flex flex-col rounded-lg border border-borderSubtle/80 bg-slate-900/50 p-4 lg:col-span-8">
          <div className="max-h-80 min-h-[180px] flex-1 space-y-3 overflow-y-auto pr-1">
            {state.messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center py-8 text-center text-xs text-slate-400">
                <Bot className="h-8 w-8 text-slate-500" />
                <p className="mt-2 font-medium text-slate-300">
                  Ask a question about {repository.owner}/{repository.name}
                </p>
                <p className="mt-1 max-w-sm text-[11px] text-slate-500">
                  Example: &ldquo;What is the purpose of this repository?&rdquo; or
                  &ldquo;Which files implement the API endpoints?&rdquo;
                </p>
              </div>
            ) : (
              state.messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`rounded-lg border p-3 text-xs ${
                    msg.role === 'user'
                      ? 'ml-8 border-sky-500/30 bg-sky-500/10 text-slate-100'
                      : 'mr-4 border-borderSubtle bg-slate-950/70 text-slate-200'
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between gap-2 text-[10px] uppercase tracking-wider text-slate-400">
                    <span>{msg.role === 'user' ? 'You' : 'GitCode AI'}</span>
                    {msg.retrieval_mode && (
                      <span className="font-mono text-slate-500">
                        {msg.retrieval_mode}
                      </span>
                    )}
                  </div>
                  <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>

                  {msg.sources && msg.sources.length > 0 && (
                    <div className="mt-3 border-t border-borderSubtle/70 pt-2">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        Sources
                      </span>
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {msg.sources.map((src, idx) => (
                          <span
                            key={`${src.file_path}-${src.line_start}-${idx}`}
                            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[10px] text-sky-300"
                          >
                            <FileCode2 className="h-3 w-3 shrink-0" />
                            {src.file_path}:L{src.line_start}-L{src.line_end}
                            {src.symbol_name ? ` (${src.symbol_name})` : ''}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleSubmit} className="mt-3 flex gap-2 border-t border-borderSubtle pt-3">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about architecture, files, dependencies, or functions..."
              aria-label="Ask AI about repository"
              disabled={state.sending}
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 outline-none focus:border-sky-500 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={state.sending || !question.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {state.sending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Thinking...
                </>
              ) : (
                <>
                  <Send className="h-3.5 w-3.5" />
                  Ask
                </>
              )}
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
