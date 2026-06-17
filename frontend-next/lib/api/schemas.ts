import { z } from 'zod';

const normalizedErrorSchema = z
  .unknown()
  .transform((v) => {
    if (v == null) return '';
    if (typeof v === 'string') return v;
    if (typeof v === 'object') {
      const obj = v as Record<string, unknown>;
      const detail = obj?.detail;
      if (typeof detail === 'string' && detail.trim()) return detail.trim();
      const message = obj?.message;
      if (typeof message === 'string' && message.trim()) return message.trim();
      if (Object.keys(obj).length === 0) return '';
      try {
        return JSON.stringify(obj);
      } catch {
        return String(v);
      }
    }
    return String(v);
  })
  .default('');

export const opencodeProviderSchema = z.object({
  name: z.string().default(''),
  enabled: z.boolean().default(true),
  base_url: z.string().default(''),
  api_key: z.string().optional().default(''),
  api_key_set: z.boolean().optional(),
  clear_api_key: z.boolean().optional().default(false),
  models: z.array(z.string()).default([]),
  headers: z.record(z.string(), z.string()).default({}),
  options: z.record(z.string(), z.any()).default({}),
});

export const configSchema = z.object({
  openai_api_key: z.string().optional().default(''),
  openai_api_key_set: z.boolean().optional(),
  openai_base_url: z.string().optional().default(''),
  openai_model: z.string().optional().default(''),
  opencode_model: z.string().optional().default(''),
  opencode_providers: z.array(opencodeProviderSchema).default([]),
  openrouter_api_key: z.string().optional().default(''),
  openrouter_base_url: z.string().optional().default(''),
  openrouter_model: z.string().optional().default(''),
  fuzz_time_budget: z.number().int().nonnegative().default(900),
  sherpa_run_unlimited_round_budget_sec: z.number().int().nonnegative().default(7200),
  sherpa_run_plateau_idle_growth_sec: z.number().int().min(30).max(86400).default(600),
  fuzz_use_docker: z.boolean().default(true),
  fuzz_docker_image: z.string().default('auto'),
  sherpa_git_mirrors: z.string().default(''),
  sherpa_docker_http_proxy: z.string().default(''),
  sherpa_docker_https_proxy: z.string().default(''),
  sherpa_docker_no_proxy: z.string().default(''),
  sherpa_docker_proxy_host: z.string().default('host.docker.internal'),
  version: z.number().int().default(1),
});

export const childStatusSchema = z.object({
  total: z.number().int().default(0),
  queued: z.number().int().default(0),
  running: z.number().int().default(0),
  success: z.number().int().default(0),
  error: z.number().int().default(0),
});

export const taskSummarySchema = z.object({
  job_id: z.string(),
  status: z.string(),
  repo: z.string().nullable().optional(),
  updated_at_iso: z.string().nullable().optional(),
  created_at_iso: z.string().nullable().optional(),
  children_status: childStatusSchema.default({ total: 0, queued: 0, running: 0, success: 0, error: 0 }),
  child_count: z.number().int().default(0),
  active_child_id: z.string().nullable().optional(),
  active_child_status: z.string().nullable().optional(),
  error: normalizedErrorSchema.optional(),
  result: z.string().nullable().optional(),
});

export const taskListSchema = z.object({
  items: z.array(taskSummarySchema),
});

export const childJobSchema = z.object({
  job_id: z.string(),
  status: z.string(),
  repo: z.string().nullable().optional(),
  error: normalizedErrorSchema.optional(),
  result: z.any().optional(),
  log: z.string().optional().default(''),
  updated_at: z.number().optional(),
  started_at: z.number().nullable().optional(),
  finished_at: z.number().nullable().optional(),
});

export const taskDetailSchema = z.object({
  job_id: z.string(),
  status: z.string(),
  repo: z.string().nullable().optional(),
  error: normalizedErrorSchema.optional(),
  result: z.any().optional(),
  children_status: childStatusSchema.optional(),
  children: z.array(childJobSchema).optional().default([]),
});

export const systemSchema = z.object({
  ok: z.boolean().default(false),
  server_time_iso: z.string().optional(),
  uptime_sec: z.number().optional(),
  jobs: z
    .object({
      total: z.number().int().default(0),
      queued: z.number().int().default(0),
      running: z.number().int().default(0),
      success: z.number().int().default(0),
      error: z.number().int().default(0),
    })
    .default({ total: 0, queued: 0, running: 0, success: 0, error: 0 }),
  active_jobs: z.array(z.any()).optional().default([]),
  workers: z.object({ max: z.number().int().default(0) }).optional(),
});

export type WebConfig = z.infer<typeof configSchema>;
export type OpencodeProvider = z.infer<typeof opencodeProviderSchema>;
export type TaskSummary = z.infer<typeof taskSummarySchema>;
export type TaskDetail = z.infer<typeof taskDetailSchema>;
export type SystemStatus = z.infer<typeof systemSchema>;

// ── Memory ──

export const memoryResultSchema = z.object({
  slug: z.string(),
  type: z.string(),
  title: z.string(),
  score: z.number().default(0),
  snippet: z.string().default(''),
});

export const memorySearchResponseSchema = z.object({
  enabled: z.boolean().default(false),
  results: z.array(memoryResultSchema).default([]),
  total: z.number().int().default(0),
  error: z.string().optional(),
});

export const memoryPagesResponseSchema = z.object({
  enabled: z.boolean().default(false),
  results: z.array(memoryResultSchema).default([]),
  total: z.number().int().default(0),
  error: z.string().optional(),
});

export const memoryPageResponseSchema = z.object({
  enabled: z.boolean().default(true),
  page: z.any(),
});

export const memoryUpdateResponseSchema = z.object({
  ok: z.boolean(),
  slug: z.string(),
});

export const memoryDeleteResponseSchema = z.object({
  ok: z.boolean(),
  slug: z.string(),
});

export type MemoryResult = z.infer<typeof memoryResultSchema>;
export type MemorySearchResponse = z.infer<typeof memorySearchResponseSchema>;
export type MemoryPagesResponse = z.infer<typeof memoryPagesResponseSchema>;
export type MemoryPageResponse = z.infer<typeof memoryPageResponseSchema>;

// Protocol Knowledge

export const evidenceRefSchema = z.object({
  document_id: z.string(),
  document_name: z.string().default(''),
  page: z.number().nullable().optional(),
  section_no: z.string().default(''),
  clause_no: z.string().default(''),
  table_no: z.string().default(''),
  row_no: z.number().nullable().optional(),
  chunk_id: z.string().default(''),
  quote: z.string().default(''),
});

export const importFailureSchema = z.object({
  code: z.string(),
  message: z.string(),
  page: z.number().nullable().optional(),
  locator: z.string().default(''),
});

export const importQualitySummarySchema = z.object({
  page_count: z.number().int().default(0),
  section_count: z.number().int().default(0),
  table_count: z.number().int().default(0),
  key_item_count: z.number().int().default(0),
  chunk_count: z.number().int().default(0),
  failed: z.array(importFailureSchema).default([]),
  duplicate_of: z.string().nullable().optional(),
  parser: z.string().default(''),
});

export const protocolProjectSchema = z.object({
  project_id: z.string(),
  name: z.string(),
  protocol_type: z.string().default(''),
  current_version: z.string().default(''),
  description: z.string().default(''),
  created_at: z.string().default(''),
  updated_at: z.string().default(''),
});

export const protocolProjectsResponseSchema = z.object({
  items: z.array(protocolProjectSchema).default([]),
});

export const protocolDocumentSchema = z.object({
  document_id: z.string(),
  project_id: z.string(),
  filename: z.string(),
  file_type: z.string().default(''),
  file_hash: z.string(),
  storage_path: z.string().default(''),
  source: z.string().default(''),
  version: z.string().default(''),
  import_status: z.string().default('pending'),
  quality_summary: importQualitySummarySchema.default({}),
  duplicate_of: z.string().nullable().optional(),
  created_at: z.string().default(''),
  updated_at: z.string().default(''),
});

export const protocolDocumentsResponseSchema = z.object({
  items: z.array(protocolDocumentSchema).default([]),
});

export const sourcePointerSchema = z.object({
  document_id: z.string(),
  document_name: z.string().default(''),
  page: z.number().nullable().optional(),
  chapter_no: z.string().default(''),
  clause_no: z.string().default(''),
  table_no: z.string().default(''),
  row_no: z.number().nullable().optional(),
});

export const protocolChunkSchema = z.object({
  chunk_id: z.string(),
  project_id: z.string(),
  document_id: z.string(),
  content: z.string(),
  tags: z.array(z.string()).default([]),
  entity_labels: z.array(z.string()).default([]),
  source_pointer: sourcePointerSchema,
  quality: z.record(z.any()).default({}),
  score: z.number().default(0),
  related_chunks: z.array(z.string()).default([]),
});

export const protocolSearchResponseSchema = z.object({
  results: z.array(protocolChunkSchema).default([]),
  total: z.number().int().default(0),
  degraded: z.boolean().default(false),
  degraded_reason: z.string().default(''),
});

export const extractionRunSchema = z.object({
  run_id: z.string(),
  project_id: z.string(),
  kind: z.string(),
  status: z.string(),
  input_chunk_ids: z.array(z.string()).default([]),
  output: z.record(z.any()).default({}),
  confidence: z.number().default(0),
  conflicts: z.array(z.any()).default([]),
  error: z.string().default(''),
  created_at: z.string().default(''),
});

export const taskPackageSchema = z.object({
  package_id: z.string(),
  project_id: z.string(),
  intent: z.string(),
  normalized_input: z.string(),
  entities: z.array(z.any()).default([]),
  context_refs: z.array(evidenceRefSchema).default([]),
  constraints: z.record(z.any()).default({}),
  tools: z.array(z.any()).default([]),
  execution_policy: z.record(z.any()).default({}),
  risk_flags: z.array(z.string()).default([]),
  created_at: z.string().default(''),
});

export type ProtocolProject = z.infer<typeof protocolProjectSchema>;
export type ProtocolDocument = z.infer<typeof protocolDocumentSchema>;
export type ProtocolChunk = z.infer<typeof protocolChunkSchema>;
export type ProtocolSearchResponse = z.infer<typeof protocolSearchResponseSchema>;
export type ExtractionRun = z.infer<typeof extractionRunSchema>;
export type TaskPackage = z.infer<typeof taskPackageSchema>;
