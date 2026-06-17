'use client';

import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Divider,
  FormControl,
  InputLabel,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import DataObjectIcon from '@mui/icons-material/DataObject';
import DriveFolderUploadIcon from '@mui/icons-material/DriveFolderUpload';
import ManageSearchIcon from '@mui/icons-material/ManageSearch';
import PlaylistAddIcon from '@mui/icons-material/PlaylistAdd';
import {
  useCreateProtocolProjectMutation,
  useCreateProtocolTaskPackageMutation,
  useExtractProtocolFsmMutation,
  useExtractProtocolGrammarMutation,
  useParseProtocolDocumentMutation,
  useProtocolDocumentsQuery,
  useProtocolChunkSearch,
  useProtocolProjectsQuery,
  useUploadProtocolDocumentMutation,
} from '@/lib/api/hooks';
import type { ExtractionRun, ProtocolDocument, TaskPackage } from '@/lib/api/schemas';

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error || new Error('Failed to read file'));
    reader.onload = () => {
      const result = String(reader.result || '');
      const comma = result.indexOf(',');
      resolve(comma >= 0 ? result.slice(comma + 1) : result);
    };
    reader.readAsDataURL(file);
  });
}

function JsonPreview({ value }: { value: unknown }) {
  return (
    <Box
      component="pre"
      sx={{
        m: 0,
        p: 1.25,
        bgcolor: 'grey.50',
        border: '1px solid',
        borderColor: 'divider',
        borderRadius: 1,
        overflow: 'auto',
        maxHeight: 280,
        fontSize: 12,
        lineHeight: 1.55,
      }}
    >
      {JSON.stringify(value, null, 2)}
    </Box>
  );
}

export function ProtocolKnowledgePanel() {
  const projects = useProtocolProjectsQuery();
  const createProject = useCreateProtocolProjectMutation();
  const uploadDocument = useUploadProtocolDocumentMutation();
  const parseDocument = useParseProtocolDocumentMutation();
  const extractGrammar = useExtractProtocolGrammarMutation();
  const extractFsm = useExtractProtocolFsmMutation();
  const createTaskPackage = useCreateProtocolTaskPackageMutation();

  const [projectName, setProjectName] = useState('Protocol Project');
  const [protocolType, setProtocolType] = useState('');
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [query, setQuery] = useState('');
  const [taskInstruction, setTaskInstruction] = useState('');
  const [lastDocument, setLastDocument] = useState<ProtocolDocument | null>(null);
  const [lastExtraction, setLastExtraction] = useState<ExtractionRun | null>(null);
  const [lastPackage, setLastPackage] = useState<TaskPackage | null>(null);

  const search = useProtocolChunkSearch(selectedProjectId, query);
  const documents = useProtocolDocumentsQuery(selectedProjectId);

  useEffect(() => {
    if (selectedProjectId || !projects.data?.length) return;
    setSelectedProjectId(projects.data[0].project_id);
  }, [projects.data, selectedProjectId]);

  const activeProject = useMemo(
    () => projects.data?.find((p) => p.project_id === selectedProjectId),
    [projects.data, selectedProjectId],
  );

  const busy =
    createProject.isPending ||
    uploadDocument.isPending ||
    parseDocument.isPending ||
    extractGrammar.isPending ||
    extractFsm.isPending ||
    createTaskPackage.isPending;

  const handleCreateProject = async () => {
    const project = await createProject.mutateAsync({
      name: projectName,
      protocol_type: protocolType,
      current_version: '',
      description: '',
    });
    setSelectedProjectId(project.project_id);
  };

  const handleFiles = async (files: FileList | null) => {
    if (!selectedProjectId || !files?.length) return;
    for (const file of Array.from(files)) {
      const contentBase64 = await fileToBase64(file);
      const uploaded = await uploadDocument.mutateAsync({
        projectId: selectedProjectId,
        filename: file.name,
        contentBase64,
      });
      const parsed = uploaded.import_status === 'duplicate'
        ? uploaded
        : await parseDocument.mutateAsync(uploaded.document_id);
      setLastDocument(parsed);
    }
  };

  const handleExtract = async (kind: 'grammar' | 'fsm') => {
    if (!selectedProjectId) return;
    const run = kind === 'grammar'
      ? await extractGrammar.mutateAsync(selectedProjectId)
      : await extractFsm.mutateAsync(selectedProjectId);
    setLastExtraction(run);
  };

  const handleTaskPackage = async () => {
    if (!selectedProjectId || !taskInstruction.trim()) return;
    const out = await createTaskPackage.mutateAsync({ projectId: selectedProjectId, instruction: taskInstruction });
    setLastPackage(out);
  };

  return (
    <Stack spacing={2}>
      {busy ? <LinearProgress /> : null}
      {(projects.isError || createProject.isError || uploadDocument.isError || parseDocument.isError) ? (
        <Alert severity="error">
          {(projects.error as Error | undefined)?.message ||
            (createProject.error as Error | undefined)?.message ||
            (uploadDocument.error as Error | undefined)?.message ||
            (parseDocument.error as Error | undefined)?.message}
        </Alert>
      ) : null}

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 1 }}>
        <Stack spacing={2}>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5}>
            <TextField
              label="Project name"
              size="small"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              sx={{ minWidth: 220 }}
            />
            <TextField
              label="Protocol type"
              size="small"
              value={protocolType}
              onChange={(e) => setProtocolType(e.target.value)}
              sx={{ minWidth: 180 }}
            />
            <Button startIcon={<PlaylistAddIcon />} variant="contained" onClick={handleCreateProject} disabled={!projectName.trim()}>
              Create
            </Button>
          </Stack>

          <FormControl size="small" fullWidth>
            <InputLabel id="protocol-project-select-label">Active project</InputLabel>
            <Select
              labelId="protocol-project-select-label"
              label="Active project"
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
            >
              {(projects.data || []).map((project) => (
                <MenuItem key={project.project_id} value={project.project_id}>
                  {project.name} {project.protocol_type ? `(${project.protocol_type})` : ''}
                </MenuItem>
              ))}
            </Select>
          </FormControl>

          {activeProject ? (
            <Stack direction="row" spacing={1} flexWrap="wrap">
              <Chip label={activeProject.project_id.slice(0, 12)} size="small" />
              {activeProject.protocol_type ? <Chip label={activeProject.protocol_type} size="small" /> : null}
              {activeProject.current_version ? <Chip label={activeProject.current_version} size="small" /> : null}
            </Stack>
          ) : null}
        </Stack>
      </Paper>

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 1 }}>
        <Stack spacing={1.5}>
          <Typography variant="h6">Document intake</Typography>
          <Button component="label" startIcon={<DriveFolderUploadIcon />} variant="outlined" disabled={!selectedProjectId}>
            Upload and parse
            <input
              hidden
              multiple
              type="file"
              onChange={(e) => {
                void handleFiles(e.target.files);
                e.currentTarget.value = '';
              }}
            />
          </Button>
          {lastDocument ? (
            <Stack spacing={1}>
              <Typography variant="body2">
                {lastDocument.filename} - {lastDocument.import_status}
              </Typography>
              <Stack direction="row" spacing={1} flexWrap="wrap">
                <Chip label={`pages ${lastDocument.quality_summary.page_count}`} size="small" />
                <Chip label={`sections ${lastDocument.quality_summary.section_count}`} size="small" />
                <Chip label={`tables ${lastDocument.quality_summary.table_count}`} size="small" />
                <Chip label={`chunks ${lastDocument.quality_summary.chunk_count}`} size="small" />
              </Stack>
              {lastDocument.quality_summary.failed.length ? (
                <Alert severity="warning">
                  {lastDocument.quality_summary.failed.map((f) => `${f.code}: ${f.message}`).join('; ')}
                </Alert>
              ) : null}
            </Stack>
          ) : null}
          {documents.data?.length ? (
            <Stack spacing={0.75}>
              <Typography variant="subtitle2">Project documents</Typography>
              {documents.data.map((doc) => (
                <Box key={doc.document_id} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, p: 1 }}>
                  <Stack direction="row" spacing={1} flexWrap="wrap" alignItems="center">
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{doc.filename}</Typography>
                    <Chip label={doc.import_status} size="small" />
                    <Chip label={`sections ${doc.quality_summary.section_count}`} size="small" />
                    <Chip label={`tables ${doc.quality_summary.table_count}`} size="small" />
                    <Chip label={`chunks ${doc.quality_summary.chunk_count}`} size="small" />
                  </Stack>
                </Box>
              ))}
            </Stack>
          ) : null}
        </Stack>
      </Paper>

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 1 }}>
        <Stack spacing={1.5}>
          <Typography variant="h6">Search and evidence</Typography>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
            <TextField
              label="Search chunks"
              size="small"
              fullWidth
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <Button startIcon={<ManageSearchIcon />} variant="outlined" disabled={!selectedProjectId || !query.trim()} onClick={() => void search.refetch()}>
              Search
            </Button>
          </Stack>
          {search.data?.degraded ? <Alert severity="info">{search.data.degraded_reason}</Alert> : null}
          <Stack spacing={1}>
            {(search.data?.results || []).map((chunk) => (
              <Box key={chunk.chunk_id} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, p: 1.25 }}>
                <Stack direction="row" spacing={1} flexWrap="wrap" sx={{ mb: 0.75 }}>
                  <Chip label={chunk.score.toFixed(3)} size="small" />
                  {chunk.tags.map((tag) => <Chip key={tag} label={tag} size="small" />)}
                  {chunk.entity_labels.map((label) => <Chip key={label} label={label} size="small" color="primary" variant="outlined" />)}
                </Stack>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{chunk.content}</Typography>
                <Typography variant="caption" color="text.secondary">
                  {chunk.source_pointer.document_name || chunk.document_id}
                  {chunk.source_pointer.page ? ` p.${chunk.source_pointer.page}` : ''}
                  {chunk.source_pointer.clause_no ? ` clause ${chunk.source_pointer.clause_no}` : ''}
                  {chunk.source_pointer.table_no ? ` table ${chunk.source_pointer.table_no}` : ''}
                </Typography>
              </Box>
            ))}
          </Stack>
        </Stack>
      </Paper>

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 1 }}>
        <Stack spacing={1.5}>
          <Typography variant="h6">Structured extraction</Typography>
          <Stack direction="row" spacing={1} flexWrap="wrap">
            <Button startIcon={<DataObjectIcon />} variant="outlined" disabled={!selectedProjectId} onClick={() => void handleExtract('grammar')}>
              Extract Grammar
            </Button>
            <Button startIcon={<AccountTreeIcon />} variant="outlined" disabled={!selectedProjectId} onClick={() => void handleExtract('fsm')}>
              Extract FSM
            </Button>
          </Stack>
          {lastExtraction ? <JsonPreview value={lastExtraction} /> : null}
          <Divider />
          <TextField
            label="Instruction middleware"
            size="small"
            fullWidth
            value={taskInstruction}
            onChange={(e) => setTaskInstruction(e.target.value)}
          />
          <Button variant="outlined" disabled={!selectedProjectId || !taskInstruction.trim()} onClick={() => void handleTaskPackage()}>
            Build Task Package
          </Button>
          {lastPackage ? <JsonPreview value={lastPackage} /> : null}
        </Stack>
      </Paper>
    </Stack>
  );
}
