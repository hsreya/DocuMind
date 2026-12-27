import type { AppConfig, DocumentInfo } from '../types'

export const config: AppConfig = {
  max_upload_mb: 1,
  extensions: ['.pdf', '.docx', '.txt', '.md'],
  ocr_enabled: false,
  chunking: { strategy: 'structure', chunk_size: 350, chunk_overlap: 50 },
  max_chunk_tokens: 510,
  chunking_strategies: ['fixed', 'recursive', 'sentence', 'structure', 'semantic'],
}

export const makeDocument = (change: Partial<DocumentInfo> = {}): DocumentInfo => ({
  id: 'd1',
  filename: 'policy.pdf',
  file_type: 'pdf',
  size_bytes: 2048,
  sha256: 'abc',
  status: 'ready',
  error_code: null,
  error_message: null,
  title: null,
  author: null,
  page_count: 4,
  char_count: 100,
  block_count: 2,
  chunk_count: 2,
  chunking: config.chunking,
  token_counter: 'estimate-v1',
  extraction: {},
  warnings: [],
  timings_ms: { extraction: 10, chunking: 1 },
  index_status: 'indexed',
  index_error: null,
  embedding_model: 'model@1',
  embedded_count: 2,
  created_at: '2026-01-01T10:00:00Z',
  processed_at: '2026-01-01T10:00:01Z',
  ...change,
})
