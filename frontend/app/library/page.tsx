'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  Download,
  FileText,
  Filter,
  FolderUp,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  SkipForward,
  Sparkles,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { PageHeader } from '@/components/layout/page-header';
import { EmptyState, SectionCard, StatusBadge } from '@/components/layout/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useAuth } from '@/components/providers/auth-provider';
import {
  DOCUMENT_CATEGORIES,
  SUBMISSION_STATUS_META,
  type DocumentCategory,
  type SubmissionStatus,
} from '@/lib/auth/rbac';
import {
  ALLOWED_FILE_INPUT_ACCEPT,
  buildUploadQueueFromFileList,
  deriveTitleFromFilename,
  extractApiError,
  uploadDocumentToKnowledgeMemory,
  type UploadQueueItem,
} from '@/lib/upload';
import type { ProcessingStatus } from '@/lib/demo-data';

interface ProjectOption {
  id: string;
  name: string;
}

interface DocumentRow {
  id: string;
  project_id: string;
  author_id: string;
  submission_id: string | null;
  title: string;
  category: DocumentCategory;
  summary: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  processing_status: ProcessingStatus;
  processing_error?: string | null;
  extracted_entities?: {
    organizations?: string[];
    projects?: string[];
    people?: string[];
    teams?: string[];
    decisions?: { title: string; reasoning: string }[];
    problems?: { title: string }[];
    solutions?: { title: string }[];
  } | null;
  knowledge_record_count: number;
  created_at: string;
  projects: { id: string; name: string } | null;
  author: { id: string; full_name: string; email: string } | null;
  submission: { id: string; status: SubmissionStatus; version: number; review_notes: string | null } | null;
}

interface ChunkRow {
  id: string;
  chunk_index: number;
  title: string;
  content: string;
  page_number?: number | null;
  section_ref?: string | null;
  record_type: string;
  created_at: string;
}

export default function LibraryPage() {
  const { user } = useAuth();
  const [documents, setDocuments] = useState<DocumentRow[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Filters
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<string>('All');
  const [projectFilter, setProjectFilter] = useState<string>('ALL');

  // Upload form state
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadProjectId, setUploadProjectId] = useState('');
  const [uploadTitle, setUploadTitle] = useState('');
  const [uploadCategory, setUploadCategory] = useState<DocumentCategory>('Project Report');
  const [uploadSummary, setUploadSummary] = useState('');
  const [uploadQueue, setUploadQueue] = useState<UploadQueueItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadDialogError, setUploadDialogError] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const singleFileInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);

  // Detail & edit modal
  const [selected, setSelected] = useState<DocumentRow | null>(null);
  const [chunks, setChunks] = useState<ChunkRow[]>([]);
  const [loadingChunks, setLoadingChunks] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState('');
  const [editCategory, setEditCategory] = useState<DocumentCategory>('Project Report');
  const [editSummary, setEditSummary] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  // Add knowledge chunk form
  const [chunkTitle, setChunkTitle] = useState('');
  const [chunkContent, setChunkContent] = useState('');
  const [addingChunk, setAddingChunk] = useState(false);

  // Manual text / meeting transcript ingestion modal
  const [textOpen, setTextOpen] = useState(false);
  const [textSourceType, setTextSourceType] = useState<'meeting_transcript' | 'report' | 'manual_text'>('meeting_transcript');
  const [textTitle, setTextTitle] = useState('');
  const [textContent, setTextContent] = useState('');
  const [ingestingText, setIngestingText] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);

  const loadLibrary = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [docsRes, projRes] = await Promise.all([
        fetch('/api/documents', { cache: 'no-store' }),
        fetch('/api/projects', { cache: 'no-store' }),
      ]);
      const docsData = await docsRes.json().catch(() => ({}));
      const projData = await projRes.json().catch(() => ({}));
      if (!docsRes.ok) throw new Error(docsData.error || docsData.detail || 'Failed to load documents.');
      setDocuments(docsData.documents ?? []);
      const projs: ProjectOption[] = projData.projects ?? [];
      setProjects(projs);
      if (projs.length > 0) {
        setUploadProjectId((prev) =>
          prev && projs.some((p) => p.id === prev) ? prev : projs[0].id
        );
      } else {
        setUploadProjectId('');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load library.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user) loadLibrary();
  }, [user, loadLibrary]);

  const hasPendingIngestion = documents.some(
    (d) => d.processing_status === 'queued' || d.processing_status === 'processing'
  );

  useEffect(() => {
    if (!user || !hasPendingIngestion) return;
    const timer = setInterval(() => {
      fetch('/api/documents', { cache: 'no-store' })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d?.documents) {
            setDocuments(d.documents);
            if (selected) {
              const updated = (d.documents as DocumentRow[]).find((doc) => doc.id === selected.id);
              if (updated) {
                setSelected(updated);
                if (updated.processing_status === 'indexed' && chunks.length === 0) {
                  fetch(`/api/documents/${updated.id}`, { cache: 'no-store' })
                    .then((cr) => (cr.ok ? cr.json() : null))
                    .then((cd) => {
                      if (cd?.chunks) setChunks(cd.chunks);
                    })
                    .catch(() => {});
                }
              }
            }
          }
        })
        .catch(() => {});
    }, 2500);
    return () => clearInterval(timer);
  }, [user, hasPendingIngestion, selected, chunks.length]);

  const openDocument = async (doc: DocumentRow) => {
    setSelected(doc);
    setEditing(false);
    setEditTitle(doc.title);
    setEditCategory(doc.category);
    setEditSummary(doc.summary);
    setChunks([]);
    setLoadingChunks(true);
    try {
      const res = await fetch(`/api/documents/${doc.id}`, { cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setChunks(data.chunks ?? []);
      } else {
        setErrorMsg(extractApiError(data, 'Failed to load document records.'));
      }
    } catch {
      setErrorMsg('Unable to load document records.');
    } finally {
      setLoadingChunks(false);
    }
  };

  const handleQueueSelection = (files: FileList | null) => {
    setUploadDialogError(null);
    if (!files || files.length === 0) return;
    const queue = buildUploadQueueFromFileList(files);
    if (queue.length === 0) {
      setUploadQueue([]);
      setUploadDialogError('No files found in the selected folder or file list.');
      return;
    }
    setUploadQueue(queue);
    const pendingItems = queue.filter((q) => q.status === 'pending');
    if (pendingItems.length === 1 && queue.length === 1 && !uploadTitle.trim()) {
      setUploadTitle(deriveTitleFromFilename(pendingItems[0].file.name));
    } else if (pendingItems.length > 1) {
      setUploadTitle('');
    }
    if (pendingItems.length === 0) {
      setUploadDialogError(
        `No supported files selected. Allowed: ${['pdf', 'docx', 'txt', 'md', 'csv', 'json'].join(', ')}.`
      );
    }
  };

  const resetUploadDialog = () => {
    setUploadQueue([]);
    setUploadTitle('');
    setUploadSummary('');
    setUploadDialogError(null);
    if (singleFileInputRef.current) singleFileInputRef.current.value = '';
    if (folderInputRef.current) folderInputRef.current.value = '';
  };

  const handleUpload = async (submissionStatus: 'DRAFT' | 'SUBMITTED') => {
    if (!uploadProjectId) {
      setUploadDialogError('Please select a target project.');
      return;
    }
    const actionable = uploadQueue.filter((q) => q.status === 'pending' || q.status === 'failed');
    if (actionable.length === 0) {
      setUploadDialogError('Select at least one valid supported document or folder to upload.');
      return;
    }

    const isSingleCustomTitle = uploadQueue.length === 1 && actionable.length === 1;
    setUploading(true);
    setUploadDialogError(null);
    setUploadNotice(null);
    setErrorMsg(null);

    let uploadedCount = 0;
    let duplicateCount = 0;
    let failedCount = 0;

    for (const item of actionable) {
      setUploadQueue((prev) =>
        prev.map((q) => (q.id === item.id ? { ...q, status: 'uploading', message: 'Uploading to Knowledge Memory…' } : q))
      );
      try {
        const res = await uploadDocumentToKnowledgeMemory({
          file: item.file,
          projectId: uploadProjectId,
          title: isSingleCustomTitle ? uploadTitle.trim() || item.title : item.title,
          category: uploadCategory,
          summary: isSingleCustomTitle ? uploadSummary.trim() : uploadSummary.trim(),
          submissionStatus,
          relativePath: item.relativePath,
          sourcePage: 'library',
        });

        if (res.duplicate && !res.requeued) {
          duplicateCount += 1;
          setUploadQueue((prev) =>
            prev.map((q) =>
              q.id === item.id
                ? {
                    ...q,
                    status: 'duplicate',
                    documentId: res.id,
                    message: res.message || 'Duplicate detected — already indexed in Knowledge Memory.',
                  }
                : q
            )
          );
        } else {
          uploadedCount += 1;
          setUploadQueue((prev) =>
            prev.map((q) =>
              q.id === item.id
                ? {
                    ...q,
                    status: 'queued',
                    documentId: res.id,
                    message: res.requeued
                      ? 'Re-queued failed document for indexing.'
                      : 'Uploaded — processing chunks & embeddings.',
                  }
                : q
            )
          );
        }
      } catch (err) {
        failedCount += 1;
        const msg = err instanceof Error ? err.message : 'Upload failed.';
        setUploadQueue((prev) =>
          prev.map((q) => (q.id === item.id ? { ...q, status: 'failed', message: msg } : q))
        );
      }
    }

    setUploading(false);
    await loadLibrary();

    const skippedCount = uploadQueue.filter((q) => q.status === 'skipped').length;
    const summaryParts: string[] = [];
    if (uploadedCount > 0) summaryParts.push(`${uploadedCount} uploaded & queued for indexing`);
    if (duplicateCount > 0) summaryParts.push(`${duplicateCount} duplicate skipped`);
    if (skippedCount > 0) summaryParts.push(`${skippedCount} unsupported skipped`);
    if (failedCount > 0) summaryParts.push(`${failedCount} failed`);
    const summaryText = summaryParts.join(' · ');
    if (summaryText) setUploadNotice(summaryText);

    if (failedCount === 0 && skippedCount === 0 && duplicateCount === 0 && uploadedCount > 0) {
      resetUploadDialog();
      setUploadOpen(false);
    } else if (failedCount > 0) {
      setUploadDialogError('One or more files failed to upload. Review details below and retry failed items.');
    }
  };

  const handleDownload = async (docId: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${docId}/download`, { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Unable to download document.');
      window.open(data.url, '_blank', 'noopener,noreferrer');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Download failed.');
    }
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setSavingEdit(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${selected.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: editTitle,
          category: editCategory,
          summary: editSummary,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to update document.');
      setEditing(false);
      await loadLibrary();
      setSelected((prev) =>
        prev
          ? { ...prev, title: editTitle, category: editCategory, summary: editSummary }
          : null
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Update failed.');
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (docId: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${docId}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to delete document.');
      setSelected(null);
      await loadLibrary();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  const handleAddChunk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !chunkTitle.trim() || !chunkContent.trim()) return;
    setAddingChunk(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${selected.id}/chunks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: chunkTitle,
          content: chunkContent,
          recordType: 'insight',
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to add knowledge record.');
      setChunkTitle('');
      setChunkContent('');
      setChunks((prev) => [...prev, data.chunk]);
      await loadLibrary();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Knowledge record creation failed.');
    } finally {
      setAddingChunk(false);
    }
  };

  const handleIngestText = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadProjectId || !textTitle.trim() || !textContent.trim()) return;
    setIngestingText(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/knowledge/ingest-text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectId: uploadProjectId,
          sourceType: textSourceType,
          title: textTitle,
          content: textContent,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, 'Failed to ingest text.'));
      if (data.ingestion?.status === 'failed') {
        throw new Error(data.ingestion.error || 'AI ingestion failed.');
      }
      setUploadNotice(data.ingestion?.message || 'Text queued for Knowledge Memory indexing.');
      setTextTitle('');
      setTextContent('');
      setTextOpen(false);
      await loadLibrary();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Text ingestion failed.');
    } finally {
      setIngestingText(false);
    }
  };

  const handleReprocess = async (docId: string) => {
    setReprocessing(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${docId}/ingest`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, 'Re-processing failed.'));
      if (data.ingestion?.status === 'failed') {
        throw new Error(data.ingestion.error || 'AI ingestion failed.');
      }
      setSelected((prev) =>
        prev && prev.id === docId
          ? { ...prev, processing_status: 'queued', processing_error: null }
          : prev
      );
      setUploadNotice('Document queued for Knowledge Memory re-indexing.');
      await loadLibrary();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Re-processing failed.');
    } finally {
      setReprocessing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return documents.filter((d) => {
      if (category !== 'All' && d.category !== category) return false;
      if (projectFilter !== 'ALL' && d.project_id !== projectFilter) return false;
      if (!q) return true;
      return (
        d.title.toLowerCase().includes(q) ||
        d.original_filename.toLowerCase().includes(q) ||
        (d.author?.full_name || '').toLowerCase().includes(q) ||
        d.summary.toLowerCase().includes(q)
      );
    });
  }, [documents, query, category, projectFilter]);

  const canModifySelected = (doc: DocumentRow) =>
    user?.role === 'ADMIN' ||
    (user?.role === 'MANAGER' && user.projectIds.includes(doc.project_id)) ||
    doc.author_id === user?.id;

  return (
    <div className="w-full space-y-5">
      <PageHeader
        className="mb-0"
        title="Knowledge Library"
        description="Upload, store, search and manage authorized organizational documents in Supabase Storage."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Dialog open={textOpen} onOpenChange={setTextOpen}>
              <DialogTrigger asChild>
                <Button size="sm" variant="outline" disabled={projects.length === 0}>
                  <Sparkles className="mr-2 h-4 w-4" /> Ingest text / transcript
                </Button>
              </DialogTrigger>
              <DialogContent className="max-w-lg">
                <DialogHeader>
                  <DialogTitle>Ingest transcript or manual text</DialogTitle>
                  <DialogDescription>
                    Chunks text, extracts entities/decisions, and indexes embeddings in pgvector.
                  </DialogDescription>
                </DialogHeader>
                <form onSubmit={handleIngestText} className="space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1.5">
                      <Label>Project</Label>
                      <Select value={uploadProjectId} onValueChange={setUploadProjectId}>
                        <SelectTrigger>
                          <SelectValue placeholder="Project" />
                        </SelectTrigger>
                        <SelectContent>
                          {projects.map((p) => (
                            <SelectItem key={p.id} value={p.id}>
                              {p.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-1.5">
                      <Label>Source type</Label>
                      <Select
                        value={textSourceType}
                        onValueChange={(v) =>
                          setTextSourceType(v as 'meeting_transcript' | 'report' | 'manual_text')
                        }
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="meeting_transcript">Meeting Transcript</SelectItem>
                          <SelectItem value="report">Project Report</SelectItem>
                          <SelectItem value="manual_text">Manual Text</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <Label>Title</Label>
                    <Input
                      value={textTitle}
                      onChange={(e) => setTextTitle(e.target.value)}
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Content</Label>
                    <Textarea
                      rows={6}
                      value={textContent}
                      onChange={(e) => setTextContent(e.target.value)}
                      placeholder="Paste meeting transcript, report, or technical notes…"
                      required
                    />
                  </div>
                  <Button type="submit" className="w-full" disabled={ingestingText}>
                    {ingestingText ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Indexing with Gemini…
                      </>
                    ) : (
                      'Index & submit'
                    )}
                  </Button>
                </form>
              </DialogContent>
            </Dialog>

            <Dialog
              open={uploadOpen}
              onOpenChange={(open) => {
                setUploadOpen(open);
                if (!open) {
                  setUploadDialogError(null);
                }
              }}
            >
              <DialogTrigger asChild>
                <Button size="sm" disabled={projects.length === 0}>
                  <Plus className="mr-2 h-4 w-4" /> Upload document
                </Button>
              </DialogTrigger>
            <DialogContent className="max-w-xl">
              <DialogHeader>
                <DialogTitle>Upload to Knowledge Library</DialogTitle>
                <DialogDescription>
                  Upload one or multiple files or an entire folder into central Knowledge Memory and Supabase Storage.
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-4">
                {uploadDialogError && (
                  <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
                    <AlertCircle className="h-4 w-4" />
                    <AlertDescription className="text-xs">{uploadDialogError}</AlertDescription>
                  </Alert>
                )}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label>Project</Label>
                    <Select value={uploadProjectId} onValueChange={setUploadProjectId}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select project" />
                      </SelectTrigger>
                      <SelectContent>
                        {projects.map((p) => (
                          <SelectItem key={p.id} value={p.id}>
                            {p.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1.5">
                    <Label>Category</Label>
                    <Select
                      value={uploadCategory}
                      onValueChange={(v) => setUploadCategory(v as DocumentCategory)}
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {DOCUMENT_CATEGORIES.map((c) => (
                          <SelectItem key={c} value={c}>
                            {c}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                {uploadQueue.filter((q) => q.status !== 'skipped').length <= 1 && (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="doc-title">Document title</Label>
                      <Input
                        id="doc-title"
                        value={uploadTitle}
                        onChange={(e) => setUploadTitle(e.target.value)}
                        placeholder="Auto-filled from filename if left blank"
                      />
                    </div>

                    <div className="space-y-1.5">
                      <Label htmlFor="doc-summary">Summary</Label>
                      <Textarea
                        id="doc-summary"
                        rows={2}
                        value={uploadSummary}
                        onChange={(e) => setUploadSummary(e.target.value)}
                        placeholder="Optional brief description of key findings or decisions…"
                      />
                    </div>
                  </>
                )}

                <div className="space-y-1.5">
                  <Label htmlFor="doc-file">Files or folder (PDF, DOCX, TXT, MD, CSV, JSON · max 25 MB each)</Label>
                  <div className="glass-subtle flex flex-col items-center justify-center rounded-xl border-dashed border-[rgba(183,138,232,0.35)] px-4 py-5 text-center transition-colors hover:border-[rgba(35,217,245,0.45)]">
                    <UploadCloud className="h-6 w-6 text-primary" />
                    <input
                      ref={singleFileInputRef}
                      id="doc-file"
                      type="file"
                      multiple
                      accept={ALLOWED_FILE_INPUT_ACCEPT}
                      className="sr-only"
                      onChange={(e) => handleQueueSelection(e.target.files)}
                    />
                    <input
                      ref={(el) => {
                        folderInputRef.current = el;
                        if (el) {
                          el.setAttribute('webkitdirectory', '');
                          el.setAttribute('directory', '');
                        }
                      }}
                      id="doc-folder"
                      type="file"
                      multiple
                      className="sr-only"
                      onChange={(e) => handleQueueSelection(e.target.files)}
                    />
                    <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={uploading}
                        onClick={() => singleFileInputRef.current?.click()}
                      >
                        <FileText className="mr-1.5 h-3.5 w-3.5" /> Select file(s)
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={uploading}
                        onClick={() => folderInputRef.current?.click()}
                      >
                        <FolderUp className="mr-1.5 h-3.5 w-3.5" /> Select folder
                      </Button>
                    </div>
                    <p className="mt-2 text-[11px] text-muted-foreground">
                      Folder uploads scan subfolders automatically and skip unsupported/system files.
                    </p>
                  </div>
                </div>

                {uploadQueue.length > 0 && (
                  <div className="space-y-2 rounded-xl border border-border/70 bg-secondary/20 p-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">
                        Upload queue ({uploadQueue.length} {uploadQueue.length === 1 ? 'file' : 'files'})
                      </span>
                      {!uploading && (
                        <button
                          type="button"
                          onClick={resetUploadDialog}
                          className="text-[11px] text-muted-foreground hover:text-foreground"
                        >
                          Clear
                        </button>
                      )}
                    </div>
                    <ul className="max-h-44 space-y-1.5 overflow-y-auto pr-1 text-xs">
                      {uploadQueue.map((item) => (
                        <li
                          key={item.id}
                          className="flex items-start justify-between gap-2 rounded-lg border border-border/50 bg-background/40 px-2.5 py-2"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="truncate font-medium text-foreground">{item.relativePath}</p>
                            <p className="text-[11px] text-muted-foreground">
                              {(item.file.size / 1024).toFixed(1)} KB
                              {item.message ? ` · ${item.message}` : ''}
                            </p>
                          </div>
                          <span className="shrink-0">
                            {item.status === 'uploading' && (
                              <Badge variant="outline" className="border-primary/40 text-primary text-[10px]">
                                <Loader2 className="mr-1 h-3 w-3 animate-spin" /> Uploading
                              </Badge>
                            )}
                            {item.status === 'queued' && (
                              <Badge variant="outline" className="border-success/40 text-success text-[10px]">
                                <CheckCircle2 className="mr-1 h-3 w-3" /> Queued
                              </Badge>
                            )}
                            {item.status === 'duplicate' && (
                              <Badge variant="outline" className="border-accent/40 text-accent text-[10px]">
                                <Copy className="mr-1 h-3 w-3" /> Duplicate
                              </Badge>
                            )}
                            {item.status === 'skipped' && (
                              <Badge variant="outline" className="border-warning/40 text-warning text-[10px]">
                                <SkipForward className="mr-1 h-3 w-3" /> Skipped
                              </Badge>
                            )}
                            {item.status === 'failed' && (
                              <Badge variant="destructive" className="text-[10px]">
                                Failed
                              </Badge>
                            )}
                            {item.status === 'pending' && (
                              <Badge variant="secondary" className="text-[10px]">
                                Ready
                              </Badge>
                            )}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="flex items-center justify-end gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    disabled={uploading || uploadQueue.filter((q) => q.status === 'pending' || q.status === 'failed').length === 0}
                    onClick={() => handleUpload('DRAFT')}
                  >
                    Save as draft
                  </Button>
                  <Button
                    type="button"
                    disabled={uploading || uploadQueue.filter((q) => q.status === 'pending' || q.status === 'failed').length === 0}
                    onClick={() => handleUpload('SUBMITTED')}
                  >
                    {uploading ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Uploading…
                      </>
                    ) : uploadQueue.some((q) => q.status === 'failed') ? (
                      'Retry failed'
                    ) : (
                      'Upload & index'
                    )}
                  </Button>
                </div>
              </div>
            </DialogContent>
          </Dialog>
          </div>
        }
      />

      {uploadNotice && (
        <Alert className="border-accent/40 bg-accent/10">
          <CheckCircle2 className="h-4 w-4 text-accent" />
          <AlertDescription className="text-xs text-foreground">{uploadNotice}</AlertDescription>
        </Alert>
      )}

      {errorMsg && (
        <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription className="text-xs">{errorMsg}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search documents, filenames, authors…"
            className="pl-9"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Filter className="h-4 w-4 text-muted-foreground" />
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="w-[190px]">
              <SelectValue placeholder="Category" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="All">All</SelectItem>
              {DOCUMENT_CATEGORIES.map((c) => (
                <SelectItem key={c} value={c}>
                  {c}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={projectFilter} onValueChange={setProjectFilter}>
            <SelectTrigger className="w-[180px]">
              <SelectValue placeholder="Project" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All projects</SelectItem>
              {projects.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <SectionCard
        title={`Documents (${filtered.length})`}
        description="Click any row to inspect metadata, download from private storage, or manage knowledge records."
        contentClassName="p-0"
      >
        {loading ? (
          <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-primary" /> Loading documents…
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-5">
            <EmptyState
              icon={FileText}
              title="No documents found"
              description="Upload your first document or adjust your search and project filters."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-sm">
              <thead>
                <tr className="border-b border-border text-left text-[11px] uppercase tracking-wider text-muted-foreground">
                  <th className="px-5 py-3 font-medium">Document</th>
                  <th className="px-4 py-3 font-medium">Project</th>
                  <th className="px-4 py-3 font-medium">Owner</th>
                  <th className="px-4 py-3 font-medium">Review Status</th>
                  <th className="px-4 py-3 font-medium">Processing</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((d) => {
                  const subStatus = d.submission?.status;
                  return (
                    <tr
                      key={d.id}
                      onClick={() => openDocument(d)}
                      className="cursor-pointer border-b border-[rgba(201,200,221,0.10)] transition-colors last:border-0 hover:bg-[rgba(140,55,182,0.12)]"
                    >
                      <td className="px-5 py-3.5">
                        <div className="flex items-start gap-3">
                          <FileText className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                          <div>
                            <p className="font-medium text-foreground">{d.title}</p>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {d.category} · {d.original_filename} · {(d.size_bytes / 1024).toFixed(1)} KB
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <Badge variant="secondary" className="text-[11px]">
                          {d.projects?.name || 'Project'}
                        </Badge>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-muted-foreground">
                        {d.author?.full_name || d.author?.email}
                      </td>
                      <td className="px-4 py-3.5">
                        {subStatus ? (
                          <Badge
                            variant="outline"
                            className={`text-[10px] ${SUBMISSION_STATUS_META[subStatus].badgeClass}`}
                          >
                            {SUBMISSION_STATUS_META[subStatus].label}
                          </Badge>
                        ) : (
                          <span className="text-xs text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={d.processing_status} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <Dialog open={!!selected} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle>{selected.title}</DialogTitle>
                <DialogDescription>
                  {selected.category} · {selected.original_filename} ·{' '}
                  {(selected.size_bytes / 1024).toFixed(1)} KB
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={selected.processing_status} />
                  {selected.submission && (
                    <Badge
                      variant="outline"
                      className={`text-[10px] ${SUBMISSION_STATUS_META[selected.submission.status].badgeClass}`}
                    >
                      {SUBMISSION_STATUS_META[selected.submission.status].label} (v{selected.submission.version})
                    </Badge>
                  )}
                  <Badge variant="secondary" className="text-[11px]">
                    {selected.projects?.name}
                  </Badge>

                  <div className="ml-auto flex items-center gap-2">
                    <Button
                      size="sm"
                      variant={selected.processing_status === 'failed' ? 'default' : 'outline'}
                      disabled={reprocessing}
                      onClick={() => handleReprocess(selected.id)}
                    >
                      <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${reprocessing ? 'animate-spin' : ''}`} />
                      {reprocessing
                        ? 'Indexing…'
                        : selected.processing_status === 'failed'
                          ? 'Retry ingestion'
                          : 'Re-index AI'}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleDownload(selected.id)}
                    >
                      <Download className="mr-1.5 h-3.5 w-3.5" /> Download
                    </Button>
                    {canModifySelected(selected) && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setEditing((v) => !v)}
                      >
                        <Pencil className="mr-1.5 h-3.5 w-3.5" /> Edit
                      </Button>
                    )}
                    {(user?.role === 'ADMIN' || user?.role === 'MANAGER' || selected.author_id === user?.id) && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="text-destructive hover:text-destructive"
                        onClick={() => handleDelete(selected.id)}
                      >
                        <Trash2 className="mr-1.5 h-3.5 w-3.5" /> Delete
                      </Button>
                    )}
                  </div>
                </div>

                {editing ? (
                  <form onSubmit={handleSaveEdit} className="space-y-3 rounded-lg border border-border p-4">
                    <div className="space-y-1">
                      <Label>Title</Label>
                      <Input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <Label>Category</Label>
                      <Select
                        value={editCategory}
                        onValueChange={(v) => setEditCategory(v as DocumentCategory)}
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {DOCUMENT_CATEGORIES.map((c) => (
                            <SelectItem key={c} value={c}>
                              {c}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-1">
                      <Label>Summary</Label>
                      <Textarea
                        rows={3}
                        value={editSummary}
                        onChange={(e) => setEditSummary(e.target.value)}
                      />
                    </div>
                    <div className="flex justify-end gap-2">
                      <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>
                        Cancel
                      </Button>
                      <Button type="submit" size="sm" disabled={savingEdit}>
                        {savingEdit ? 'Saving…' : 'Save changes'}
                      </Button>
                    </div>
                  </form>
                ) : (
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                      Summary
                    </p>
                    <p className="mt-1 text-sm leading-relaxed text-foreground">
                      {selected.summary || 'No summary provided.'}
                    </p>
                  </div>
                )}

                {selected.processing_error && (
                  <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
                    <AlertCircle className="h-4 w-4" />
                    <AlertDescription className="text-xs">
                      Processing error: {selected.processing_error}
                    </AlertDescription>
                  </Alert>
                )}

                {selected.extracted_entities &&
                  ((selected.extracted_entities.people?.length ?? 0) > 0 ||
                    (selected.extracted_entities.teams?.length ?? 0) > 0) && (
                    <div className="flex flex-wrap gap-1.5">
                      {(selected.extracted_entities.people ?? []).map((person) => (
                        <Badge key={person} variant="outline" className="text-[10px]">
                          Person: {person}
                        </Badge>
                      ))}
                      {(selected.extracted_entities.teams ?? []).map((team) => (
                        <Badge key={team} variant="outline" className="text-[10px] border-primary/40 text-primary">
                          Team: {team}
                        </Badge>
                      ))}
                    </div>
                  )}

                <div className="space-y-3 border-t border-border pt-4">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Knowledge records ({chunks.length})
                  </p>
                  {loadingChunks ? (
                    <p className="text-xs text-muted-foreground">Loading knowledge records…</p>
                  ) : chunks.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No knowledge chunks extracted yet. Add a structured knowledge record below.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {chunks.map((c) => (
                        <li
                          key={c.id}
                          className="glass-subtle rounded-xl p-3 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <p className="font-medium text-foreground">{c.title}</p>
                            {(c.page_number || c.section_ref) && (
                              <Badge variant="outline" className="text-[10px]">
                                {c.page_number ? `Page ${c.page_number}` : c.section_ref}
                              </Badge>
                            )}
                          </div>
                          <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{c.content}</p>
                        </li>
                      ))}
                    </ul>
                  )}

                  <form onSubmit={handleAddChunk} className="space-y-2 rounded-lg border border-border bg-card p-3">
                    <p className="text-xs font-medium text-foreground">Add knowledge record</p>
                    <Input
                      value={chunkTitle}
                      onChange={(e) => setChunkTitle(e.target.value)}
                      placeholder="Record title (e.g. Key Architectural Takeaway)"
                      className="h-8 text-xs"
                    />
                    <Textarea
                      rows={2}
                      value={chunkContent}
                      onChange={(e) => setChunkContent(e.target.value)}
                      placeholder="Concise knowledge fact, policy rule, or technical insight…"
                      className="text-xs"
                    />
                    <Button type="submit" size="sm" variant="secondary" disabled={addingChunk}>
                      {addingChunk ? 'Saving…' : 'Save knowledge record'}
                    </Button>
                  </form>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
