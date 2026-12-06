import {
  ALLOWED_DOCUMENT_EXTENSIONS,
  MAX_DOCUMENT_SIZE_BYTES,
  type DocumentCategory,
  type SubmissionStatus,
  type SubmissionType,
} from '@/lib/auth/rbac';

export const ALLOWED_FILE_INPUT_ACCEPT = '.pdf,.docx,.txt,.md,.csv,.json';

const OS_IGNORED_FILENAMES = new Set([
  '.ds_store',
  'thumbs.db',
  'desktop.ini',
  '.gitkeep',
]);

const OS_IGNORED_PATH_SEGMENTS = ['/.git/', '/__macosx/', '/node_modules/', '/.next/'];

export interface UploadQueueItem {
  id: string;
  file: File;
  relativePath: string;
  title: string;
  status: 'pending' | 'uploading' | 'queued' | 'duplicate' | 'skipped' | 'failed';
  documentId?: string;
  message?: string;
}

export interface UploadedDocumentResponse {
  id: string;
  document_id?: string;
  job_id?: string | null;
  filename: string;
  status: string;
  version?: number;
  duplicate?: boolean;
  duplicate_of?: string | null;
  requeued?: boolean;
  submission_id?: string | null;
  message?: string;
}

export function extractApiError(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== 'object') return fallback;
  const record = payload as Record<string, unknown>;
  if (typeof record.error === 'string' && record.error.trim()) {
    return record.error;
  }
  if (typeof record.detail === 'string' && record.detail.trim()) {
    return record.detail;
  }
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const msgs = record.detail
      .slice(0, 3)
      .map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          return String((item as { msg?: unknown }).msg || '');
        }
        return String(item || '');
      })
      .filter(Boolean);
    if (msgs.length > 0) return msgs.join('; ');
  }
  return fallback;
}

export function getFileExtensionWithoutDot(filename: string): string {
  const base = filename.split(/[/\\]/).pop() || filename;
  const idx = base.lastIndexOf('.');
  if (idx <= 0 || idx === base.length - 1) return '';
  return base.slice(idx + 1).toLowerCase();
}

export function deriveTitleFromFilename(filename: string): string {
  const base = (filename.split(/[/\\]/).pop() || filename).trim();
  return base.replace(/\.[^.]+$/, '') || base || 'Uploaded Document';
}

export function isIgnoredSystemFile(file: File): boolean {
  const name = file.name.toLowerCase();
  if (OS_IGNORED_FILENAMES.has(name) || name.startsWith('._')) {
    return true;
  }
  const rel = `/${((file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name)
    .replace(/\\/g, '/')
    .toLowerCase()}`;
  return OS_IGNORED_PATH_SEGMENTS.some((seg) => rel.includes(seg));
}

export function validateDocumentFile(file: File): string | null {
  const ext = getFileExtensionWithoutDot(file.name);
  if (!ext || !ALLOWED_DOCUMENT_EXTENSIONS.has(ext)) {
    return `Unsupported format (${ext ? `.${ext}` : 'no extension'}). Allowed: ${Array.from(ALLOWED_DOCUMENT_EXTENSIONS).join(', ')}`;
  }
  if (file.size === 0) {
    return 'File is empty (0 bytes).';
  }
  if (file.size > MAX_DOCUMENT_SIZE_BYTES) {
    return 'File exceeds the 25 MB upload limit.';
  }
  return null;
}

export function buildUploadQueueFromFileList(files: FileList | File[]): UploadQueueItem[] {
  const list = Array.from(files);
  const items: UploadQueueItem[] = [];
  for (let i = 0; i < list.length; i += 1) {
    const file = list[i];
    if (isIgnoredSystemFile(file)) {
      continue;
    }
    const rel = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
    const validationError = validateDocumentFile(file);
    items.push({
      id: `${i}-${rel}-${file.size}-${file.lastModified}`,
      file,
      relativePath: rel,
      title: deriveTitleFromFilename(file.name),
      status: validationError ? 'skipped' : 'pending',
      message: validationError || undefined,
    });
  }
  return items;
}

export async function uploadDocumentToKnowledgeMemory(params: {
  file: File;
  projectId: string;
  title?: string;
  category?: DocumentCategory;
  summary?: string;
  submissionStatus?: Extract<SubmissionStatus, 'DRAFT' | 'SUBMITTED'>;
  submissionType?: SubmissionType;
  relativePath?: string;
  sourcePage?: string;
  participants?: string[];
}): Promise<UploadedDocumentResponse> {
  const validationError = validateDocumentFile(params.file);
  if (validationError) {
    throw new Error(validationError);
  }

  const fd = new FormData();
  fd.append('file', params.file, params.file.name);
  fd.append('projectId', params.projectId);
  fd.append('title', (params.title || deriveTitleFromFilename(params.file.name)).trim());
  fd.append('category', params.category || 'Project Report');
  fd.append('summary', (params.summary || '').trim());
  fd.append('submissionStatus', params.submissionStatus || 'SUBMITTED');
  if (params.submissionType) {
    fd.append('submissionType', params.submissionType);
  }
  if (params.relativePath) {
    fd.append('relativePath', params.relativePath);
  }
  if (params.sourcePage) {
    fd.append('sourcePage', params.sourcePage);
  }
  if (params.participants && params.participants.length > 0) {
    fd.append('participants', params.participants.join(', '));
  }

  const res = await fetch('/api/documents/upload', {
    method: 'POST',
    body: fd,
    credentials: 'include',
    cache: 'no-store',
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(extractApiError(data, `Upload failed (${res.status}).`));
  }
  return (data.document || data) as UploadedDocumentResponse;
}
