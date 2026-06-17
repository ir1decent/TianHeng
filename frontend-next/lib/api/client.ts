import {
  configSchema,
  systemSchema,
  taskDetailSchema,
  taskListSchema,
  memorySearchResponseSchema,
  memoryPagesResponseSchema,
  memoryPageResponseSchema,
  memoryUpdateResponseSchema,
  memoryDeleteResponseSchema,
  protocolProjectsResponseSchema,
  protocolProjectSchema,
  protocolDocumentSchema,
  protocolDocumentsResponseSchema,
  protocolSearchResponseSchema,
  extractionRunSchema,
  taskPackageSchema,
  type WebConfig,
  type SystemStatus,
  type TaskDetail,
  type TaskSummary,
  type MemorySearchResponse,
  type MemoryPagesResponse,
  type MemoryPageResponse,
  type ProtocolProject,
  type ProtocolDocument,
  type ProtocolSearchResponse,
  type ExtractionRun,
  type TaskPackage,
} from './schemas';

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE || '/api').replace(/\/$/, '');

function extractErrorDetail(status: number, text: string, contentType: string | null): string {
  const trimmed = text.trim();
  if (!trimmed) return `HTTP ${status}`;

  const isJson = (contentType || '').includes('application/json');
  if (isJson) {
    try {
      const data = JSON.parse(trimmed);
      const detail = data?.detail;
      if (typeof detail === 'string' && detail.trim()) {
        return detail.trim();
      }
    } catch {
      // Fall through to plain-text handling.
    }
  }

  return trimmed.slice(0, 300);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    cache: 'no-store',
  });

  const text = await res.text();
  const contentType = res.headers.get('content-type');

  if (!res.ok) {
    throw new Error(extractErrorDetail(res.status, text, contentType));
  }

  if (!text) {
    return {} as T;
  }

  const isJson = (contentType || '').includes('application/json');
  if (!isJson) {
    throw new Error(`Expected JSON response from ${path}, got ${contentType || 'unknown content type'}`);
  }

  return JSON.parse(text) as T;
}

export async function getConfig(): Promise<WebConfig> {
  const data = await request<unknown>('/config');
  return configSchema.parse(data);
}

export async function putConfig(cfg: WebConfig): Promise<{ ok: boolean }> {
  return request('/config', { method: 'PUT', body: JSON.stringify(cfg) });
}

export async function getSystem(): Promise<SystemStatus> {
  const data = await request<unknown>('/system');
  return systemSchema.parse(data);
}

export async function getTasks(): Promise<TaskSummary[]> {
  const data = await request<unknown>('/tasks');
  return taskListSchema.parse(data).items;
}

export async function getTask(jobId: string): Promise<TaskDetail> {
  const data = await request<unknown>(`/task/${encodeURIComponent(jobId)}`);
  return taskDetailSchema.parse(data);
}

export async function stopTask(jobId: string): Promise<{ accepted: boolean; reason: string; status: string }> {
  return request(`/task/${encodeURIComponent(jobId)}/stop`, { method: 'POST' });
}

export async function deleteTask(jobId: string): Promise<{ ok: boolean; job_id: string }> {
  return request(`/task/${encodeURIComponent(jobId)}`, { method: 'DELETE' });
}

export interface SubmitTaskInput {
  repoUrl: string;
  model?: string;
  totalTimeBudget: number;
  runTimeBudget: number;
  maxTokens: number;
}

export async function submitTask(input: SubmitTaskInput): Promise<{ job_id: string; status: string }> {
  return request('/task', {
    method: 'POST',
    body: JSON.stringify({
      jobs: [
        {
          code_url: input.repoUrl,
          model: input.model || undefined,
          max_tokens: input.maxTokens,
          docker: true,
          docker_image: 'auto',
          time_budget: input.totalTimeBudget,
          total_time_budget: input.totalTimeBudget,
          run_time_budget: input.runTimeBudget,
        },
      ],
      auto_init: true,
      build_images: true,
      force_build: false,
      force_clone: false,
    }),
  });
}

// ── Memory ──

export async function searchMemory(q: string, type?: string): Promise<MemorySearchResponse> {
  const params = new URLSearchParams({ q });
  if (type) params.set('type', type);
  const data = await request<unknown>(`/memory/search?${params.toString()}`);
  return memorySearchResponseSchema.parse(data);
}

export async function listMemoryPages(type: string, limit = 50, offset = 0): Promise<MemoryPagesResponse> {
  const params = new URLSearchParams({ type, limit: String(limit), offset: String(offset) });
  const data = await request<unknown>(`/memory/pages?${params.toString()}`);
  return memoryPagesResponseSchema.parse(data);
}

export async function getMemoryPage(slug: string): Promise<MemoryPageResponse> {
  const data = await request<unknown>(`/memory/page/${encodeURIComponent(slug)}`);
  return memoryPageResponseSchema.parse(data);
}

export async function updateMemoryPage(slug: string, frontmatter: Record<string, unknown>): Promise<{ ok: boolean; slug: string }> {
  const data = await request<unknown>(`/memory/page/${encodeURIComponent(slug)}`, {
    method: 'PUT',
    body: JSON.stringify(frontmatter),
  });
  return memoryUpdateResponseSchema.parse(data);
}

export async function deleteMemoryPage(slug: string): Promise<{ ok: boolean; slug: string }> {
  const data = await request<unknown>(`/memory/page/${encodeURIComponent(slug)}`, {
    method: 'DELETE',
  });
  return memoryDeleteResponseSchema.parse(data);
}

// Protocol Knowledge

export interface CreateProtocolProjectInput {
  name: string;
  protocol_type?: string;
  current_version?: string;
  description?: string;
}

export interface UploadProtocolDocumentInput {
  projectId: string;
  filename: string;
  contentBase64: string;
  source?: string;
  version?: string;
}

export async function listProtocolProjects(): Promise<ProtocolProject[]> {
  const data = await request<unknown>('/protocol/projects');
  return protocolProjectsResponseSchema.parse(data).items;
}

export async function createProtocolProject(input: CreateProtocolProjectInput): Promise<ProtocolProject> {
  const data = await request<unknown>('/protocol/projects', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return protocolProjectSchema.parse(data);
}

export async function uploadProtocolDocument(input: UploadProtocolDocumentInput): Promise<ProtocolDocument> {
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(input.projectId)}/documents`, {
    method: 'POST',
    body: JSON.stringify({
      filename: input.filename,
      content_base64: input.contentBase64,
      source: input.source || '',
      version: input.version || '',
    }),
  });
  return protocolDocumentSchema.parse(data);
}

export async function listProtocolDocuments(projectId: string): Promise<ProtocolDocument[]> {
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(projectId)}/documents`);
  return protocolDocumentsResponseSchema.parse(data).items;
}

export async function parseProtocolDocument(documentId: string): Promise<ProtocolDocument> {
  const data = await request<unknown>(`/protocol/documents/${encodeURIComponent(documentId)}/parse`, {
    method: 'POST',
  });
  return protocolDocumentSchema.parse(data);
}

export async function searchProtocolChunks(projectId: string, q: string, topK = 8): Promise<ProtocolSearchResponse> {
  const params = new URLSearchParams({ q, top_k: String(topK) });
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(projectId)}/chunks/search?${params.toString()}`);
  return protocolSearchResponseSchema.parse(data);
}

export async function extractProtocolGrammar(projectId: string): Promise<ExtractionRun> {
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(projectId)}/extract/grammar`, {
    method: 'POST',
  });
  return extractionRunSchema.parse(data);
}

export async function extractProtocolFsm(projectId: string): Promise<ExtractionRun> {
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(projectId)}/extract/fsm`, {
    method: 'POST',
  });
  return extractionRunSchema.parse(data);
}

export async function createProtocolTaskPackage(projectId: string, instruction: string): Promise<TaskPackage> {
  const data = await request<unknown>(`/protocol/projects/${encodeURIComponent(projectId)}/task-package`, {
    method: 'POST',
    body: JSON.stringify({ instruction }),
  });
  return taskPackageSchema.parse(data);
}
