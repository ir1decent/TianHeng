'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  getConfig,
  getSystem,
  getTask,
  getTasks,
  putConfig,
  stopTask,
  deleteTask,
  submitTask,
  searchMemory,
  listMemoryPages,
  getMemoryPage,
  updateMemoryPage,
  deleteMemoryPage,
  listProtocolProjects,
  createProtocolProject,
  uploadProtocolDocument,
  listProtocolDocuments,
  parseProtocolDocument,
  searchProtocolChunks,
  extractProtocolGrammar,
  extractProtocolFsm,
  createProtocolTaskPackage,
  type SubmitTaskInput,
  type CreateProtocolProjectInput,
  type UploadProtocolDocumentInput,
} from './client';
import type { WebConfig } from './schemas';

export function useSystemQuery() {
  return useQuery({
    queryKey: ['system'],
    queryFn: getSystem,
    refetchInterval: 2000,
  });
}

export function useTasksQuery() {
  return useQuery({
    queryKey: ['tasks'],
    queryFn: getTasks,
    refetchInterval: 3000,
  });
}

export function useTaskDetailQuery(taskId: string | null) {
  return useQuery({
    queryKey: ['task', taskId],
    queryFn: () => getTask(taskId as string),
    enabled: Boolean(taskId),
    refetchInterval: 2000,
  });
}

export function useConfigQuery() {
  return useQuery({
    queryKey: ['config'],
    queryFn: getConfig,
  });
}

export function useSaveConfigMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (cfg: WebConfig) => putConfig(cfg),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['config'] });
      void qc.invalidateQueries({ queryKey: ['system'] });
    },
  });
}

export function useSubmitTaskMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: SubmitTaskInput) => submitTask(input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['tasks'] });
      void qc.invalidateQueries({ queryKey: ['system'] });
    },
  });
}

export function useStopTaskMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (taskId: string) => stopTask(taskId),
    onSuccess: (_out, taskId) => {
      void qc.invalidateQueries({ queryKey: ['tasks'] });
      void qc.invalidateQueries({ queryKey: ['task', taskId] });
      void qc.invalidateQueries({ queryKey: ['system'] });
    },
  });
}

export function useDeleteTaskMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (taskId: string) => deleteTask(taskId),
    onSuccess: (_out, taskId) => {
      void qc.invalidateQueries({ queryKey: ['tasks'] });
      void qc.invalidateQueries({ queryKey: ['task', taskId] });
      void qc.invalidateQueries({ queryKey: ['system'] });
    },
  });
}

// ── Memory ──

export function useMemorySearch(q: string, type: string) {
  return useQuery({
    queryKey: ['memory', 'search', q, type],
    queryFn: () => searchMemory(q, type || undefined),
    enabled: q.length > 0,
  });
}

export function useMemoryPages(type: string) {
  return useQuery({
    queryKey: ['memory', 'pages', type],
    queryFn: () => listMemoryPages(type),
  });
}

export function useMemoryPage(slug: string | null) {
  return useQuery({
    queryKey: ['memory', 'page', slug],
    queryFn: () => getMemoryPage(slug as string),
    enabled: Boolean(slug),
  });
}

export function useUpdateMemoryPageMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ slug, frontmatter }: { slug: string; frontmatter: Record<string, unknown> }) =>
      updateMemoryPage(slug, frontmatter),
    onSuccess: (_data, variables) => {
      void qc.invalidateQueries({ queryKey: ['memory', 'page', variables.slug] });
      void qc.invalidateQueries({ queryKey: ['memory', 'pages'] });
      void qc.invalidateQueries({ queryKey: ['memory', 'search'] });
    },
  });
}

export function useDeleteMemoryPageMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (slug: string) => deleteMemoryPage(slug),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['memory', 'pages'] });
      void qc.invalidateQueries({ queryKey: ['memory', 'search'] });
    },
  });
}

// Protocol Knowledge

export function useProtocolProjectsQuery() {
  return useQuery({
    queryKey: ['protocol', 'projects'],
    queryFn: listProtocolProjects,
  });
}

export function useCreateProtocolProjectMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateProtocolProjectInput) => createProtocolProject(input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['protocol', 'projects'] });
    },
  });
}

export function useUploadProtocolDocumentMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: UploadProtocolDocumentInput) => uploadProtocolDocument(input),
    onSuccess: (_doc, input) => {
      void qc.invalidateQueries({ queryKey: ['protocol', 'projects'] });
      void qc.invalidateQueries({ queryKey: ['protocol', 'documents', input.projectId] });
      void qc.invalidateQueries({ queryKey: ['protocol', 'search', input.projectId] });
    },
  });
}

export function useProtocolDocumentsQuery(projectId: string) {
  return useQuery({
    queryKey: ['protocol', 'documents', projectId],
    queryFn: () => listProtocolDocuments(projectId),
    enabled: Boolean(projectId),
  });
}

export function useParseProtocolDocumentMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) => parseProtocolDocument(documentId),
    onSuccess: (doc) => {
      void qc.invalidateQueries({ queryKey: ['protocol', 'documents', doc.project_id] });
      void qc.invalidateQueries({ queryKey: ['protocol', 'search', doc.project_id] });
    },
  });
}

export function useProtocolChunkSearch(projectId: string, q: string) {
  return useQuery({
    queryKey: ['protocol', 'search', projectId, q],
    queryFn: () => searchProtocolChunks(projectId, q),
    enabled: Boolean(projectId && q.trim()),
  });
}

export function useExtractProtocolGrammarMutation() {
  return useMutation({
    mutationFn: (projectId: string) => extractProtocolGrammar(projectId),
  });
}

export function useExtractProtocolFsmMutation() {
  return useMutation({
    mutationFn: (projectId: string) => extractProtocolFsm(projectId),
  });
}

export function useCreateProtocolTaskPackageMutation() {
  return useMutation({
    mutationFn: ({ projectId, instruction }: { projectId: string; instruction: string }) =>
      createProtocolTaskPackage(projectId, instruction),
  });
}
