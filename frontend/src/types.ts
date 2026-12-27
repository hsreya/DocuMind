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
}

export interface IndexInfo {
  embedding_model: string
  model_key: string
  dimensions: number
  max_chunk_tokens: number
  vectors: number
  documents: Record<IndexStatus, number>
}

export interface NearestChunk extends Chunk {
  document_id: string
  document_name: string
  similarity: number
}
