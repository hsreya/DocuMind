export type FileType = 'pdf' | 'docx' | 'txt' | 'md'
export type DocumentStatus = 'queued' | 'processing' | 'ready' | 'failed'
export type IndexStatus = 'pending' | 'indexing' | 'indexed' | 'failed'
export type ChunkingStrategy = 'fixed' | 'recursive' | 'sentence' | 'structure' | 'semantic'

export interface ChunkingConfig {
  strategy: ChunkingStrategy
  chunk_size: number
  chunk_overlap: number
}

export interface DocumentWarning {
  code: string
  message: string
  pages: number[]
}

export interface DocumentInfo {
  id: string
  filename: string
  file_type: FileType
  size_bytes: number
  sha256: string
  status: DocumentStatus
  error_code: string | null
  error_message: string | null
  title: string | null
  author: string | null
  page_count: number | null
  char_count: number
  block_count: number
  chunk_count: number
  chunking: ChunkingConfig
  token_counter: string | null
  extraction: Record<string, unknown>
  warnings: DocumentWarning[]
  timings_ms: Record<string, number>
  index_status: IndexStatus
  index_error: string | null
  embedding_model: string | null
  embedded_count: number
  created_at: string
  processed_at: string | null
}

export interface Block {
  index: number
  type: 'heading' | 'paragraph' | 'list' | 'table' | 'code'
  text: string
  level: number | null
  page_number: number | null
  line_start: number | null
  line_end: number | null
  section_path: string[]
  ocr: boolean
}

export interface Chunk {
  chunk_id: string
  index: number
  text: string
  context: string
  page_start: number | null
  page_end: number | null
  line_start: number | null
  line_end: number | null
  section_path: string[]
  token_count: number
}

export interface Page<T> {
  items: T[]
  total: number
}

export interface ChunkPage extends Page<Chunk> {
  stats: { count: number; min_tokens: number; median_tokens: number; max_tokens: number }
  chunking: ChunkingConfig
}

export interface AppConfig {
  max_upload_mb: number
  extensions: string[]
  ocr_enabled: boolean
  chunking: ChunkingConfig
  max_chunk_tokens: number
  chunking_strategies: ChunkingStrategy[]
  language_model: { service: string; model: string; configured: boolean; privacy: string }
}

export interface IndexInfo {
  embedding_model: string
  reranker_model: string
  model_key: string
  dimensions: number
  max_chunk_tokens: number
  vectors: number
  documents: Record<IndexStatus, number>
}

export type SearchMode = 'hybrid' | 'semantic' | 'keyword'

export interface SearchFilters {
  document_ids?: string[]
  collection_ids?: string[]
  file_types?: FileType[]
  added_from?: string
  added_before?: string
  section?: string
  page_from?: number
  page_to?: number
}

export interface SearchRequest {
  query: string
  mode: SearchMode
  rerank: boolean
  filters: SearchFilters
  context_tokens: number
}

/** A place in one of the ranked lists, counted from 1. */
export interface Ranked {
  rank: number
  score: number
}

export interface SearchHit extends Chunk {
  document_id: string
  document_name: string
  semantic: Ranked | null
  keyword: Ranked | null
  fused_score: number | null
  relevance: number | null
}

export interface Passage {
  number: number
  document_id: string
  document_name: string
  chunk_ids: string[]
  chunk_index: number
  text: string
  section_path: string[]
  page_start: number | null
  page_end: number | null
  line_start: number | null
  line_end: number | null
}

export interface SearchResponse {
  items: SearchHit[]
  diagnostics: {
    mode: SearchMode
    reranked: boolean
    keywords: string[]
    semantic_candidates: number
    keyword_candidates: number
    timings_ms: Record<string, number>
  }
  context: {
    passages: Passage[]
    token_count: number
    duplicates: number
    over_budget: number
  } | null
}

export interface AnswerRequest {
  question: string
  filters: SearchFilters
  rewrite: boolean
}

/** One source of one sentence. `verified` means the quote really stands in the passage. */
export interface Citation {
  passage: number
  verified: boolean
  quote: string | null
  chunk_index: number | null
  page: number | null
  line: number | null
}

export type AnswerStatus = 'answered' | 'not_enough_evidence' | 'unsupported'

export interface AnswerChecks {
  citations: number
  verified: number
  unknown_passages: number
  uncited_sentences: string[]
}

export type AnswerEvent =
  | { type: 'sources'; service: string; model: string; variants: string[]; passages: Passage[] }
  | { type: 'text'; text: string }
  | ({ type: 'citation' } & Citation)
  | {
      type: 'done'
      status: AnswerStatus
      checks: AnswerChecks
      timings_ms: Record<string, number>
    }
  | { type: 'error'; code: string; message: string }

export interface Collection {
  id: string
  name: string
  document_ids: string[]
  created_at: string
}
