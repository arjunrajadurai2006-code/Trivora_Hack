'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Calendar,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
  Flag,
  FolderKanban,
  FolderUp,
  Lightbulb,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldAlert,
  SkipForward,
  Sparkles,
  UploadCloud,
  Users,
} from 'lucide-react';
import { PageHeader } from '@/components/layout/page-header';
import { EmptyState, SectionCard } from '@/components/layout/shared';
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
  ALLOWED_FILE_INPUT_ACCEPT,
  buildUploadQueueFromFileList,
  extractApiError,
  uploadDocumentToKnowledgeMemory,
  type UploadQueueItem,
} from '@/lib/upload';
import { cn } from '@/lib/utils';

interface ProjectOption {
  id: string;
  name: string;
}

interface TimelineRow {
  id: string;
  date: string;
  title: string;
  description: string;
  projectId: string;
  project: string;
  kind: 'decision' | 'milestone' | 'discussion' | 'incident' | 'update' | 'solution' | 'event';
  participants: string[];
}

type KindFilter = 'ALL' | TimelineRow['kind'];

interface KindConfig {
  label: string;
  shortLabel: string;
  icon: React.ElementType;
  nodeClass: string;
  badgeClass: string;
  accentBorderClass?: string;
  isImportant?: boolean;
}

const kindMeta: Record<TimelineRow['kind'], KindConfig> = {
  decision: {
    label: 'Decision',
    shortLabel: 'Decisions',
    icon: CheckCircle2,
    nodeClass: 'border-warning/50 bg-[#1B1829] text-warning',
    badgeClass: 'border-warning/35 bg-warning/10 text-warning',
    accentBorderClass: 'border-l-2 border-l-warning/75',
    isImportant: true,
  },
  solution: {
    label: 'Solution',
    shortLabel: 'Solutions',
    icon: Lightbulb,
    nodeClass: 'border-success/50 bg-[#112428] text-success',
    badgeClass: 'border-success/35 bg-success/10 text-success',
    accentBorderClass: 'border-l-2 border-l-success/75',
    isImportant: true,
  },
  incident: {
    label: 'Problem / Incident',
    shortLabel: 'Incidents',
    icon: ShieldAlert,
    nodeClass: 'border-destructive/50 bg-[#261626] text-destructive',
    badgeClass: 'border-destructive/35 bg-destructive/10 text-destructive',
    accentBorderClass: 'border-l-2 border-l-destructive/75',
    isImportant: true,
  },
  milestone: {
    label: 'Report',
    shortLabel: 'Reports',
    icon: FileText,
    nodeClass: 'border-[rgba(35,217,245,0.45)] bg-[#10203A] text-[#23D9F5]',
    badgeClass: 'border-[rgba(35,217,245,0.3)] bg-[rgba(35,217,245,0.1)] text-[#78E8F5]',
  },
  update: {
    label: 'Project Update',
    shortLabel: 'Updates',
    icon: Flag,
    nodeClass: 'border-[rgba(183,138,232,0.45)] bg-[#1B183B] text-[#B78AE8]',
    badgeClass: 'border-[rgba(183,138,232,0.32)] bg-[rgba(140,55,182,0.14)] text-[#D6BAFF]',
  },
  discussion: {
    label: 'Discussion / Transcript',
    shortLabel: 'Discussions',
    icon: MessageSquare,
    nodeClass: 'border-[rgba(183,138,232,0.42)] bg-[#171636] text-[#B78AE8]',
    badgeClass: 'border-[rgba(183,138,232,0.28)] bg-[rgba(98,59,190,0.16)] text-[#C8B2FF]',
  },
  event: {
    label: 'Important Event',
    shortLabel: 'Key Events',
    icon: Sparkles,
    nodeClass: 'border-[rgba(120,232,245,0.45)] bg-[#11223E] text-[#78E8F5]',
    badgeClass: 'border-[rgba(120,232,245,0.3)] bg-[rgba(35,217,245,0.1)] text-[#78E8F5]',
    accentBorderClass: 'border-l-2 border-l-[rgba(35,217,245,0.65)]',
  },
};

const KIND_FILTER_ORDER: TimelineRow['kind'][] = [
  'decision',
  'solution',
  'incident',
  'milestone',
  'discussion',
  'update',
  'event',
];

const DESCRIPTION_PREVIEW_LIMIT = 220;

interface ParsedDateInfo {
  dayKey: string;
  dayHeading: string;
  shortDate: string;
  timeLabel: string | null;
}

function parseEventDate(raw: string): ParsedDateInfo {
  if (!raw) {
    return {
      dayKey: 'undated',
      dayHeading: 'Date not recorded',
      shortDate: 'No date',
      timeLabel: null,
    };
  }

  const trimmed = raw.trim();
  const isDateOnly = /^\d{4}-\d{2}-\d{2}$/.test(trimmed);

  let d: Date;
  if (isDateOnly) {
    const [y, m, day] = trimmed.split('-').map(Number);
    d = new Date(y, m - 1, day);
  } else {
    d = new Date(trimmed);
  }

  if (Number.isNaN(d.getTime())) {
    return {
      dayKey: 'undated',
      dayHeading: 'Date not recorded',
      shortDate: trimmed,
      timeLabel: null,
    };
  }

  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  const dayKey = `${year}-${month}-${day}`;

  const dayHeading = d.toLocaleDateString('en-US', {
    weekday: 'long',
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
  const shortDate = d.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
  });

  const isMidnight =
    isDateOnly ||
    (d.getHours() === 0 && d.getMinutes() === 0 && d.getSeconds() === 0) ||
    /T00:00:00(?:\.0+)?(?:Z|[+-]00:00)?$/.test(trimmed);

  const timeLabel = isMidnight
    ? null
    : d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });

  return { dayKey, dayHeading, shortDate, timeLabel };
}

interface TimelineDateGroup {
  dayKey: string;
  dayHeading: string;
  shortDate: string;
  items: { event: TimelineRow; dateInfo: ParsedDateInfo }[];
}

function groupEventsByDate(events: TimelineRow[]): TimelineDateGroup[] {
  const map = new Map<string, TimelineDateGroup>();

  for (const event of events) {
    const dateInfo = parseEventDate(event.date);
    let group = map.get(dateInfo.dayKey);
    if (!group) {
      group = {
        dayKey: dateInfo.dayKey,
        dayHeading: dateInfo.dayHeading,
        shortDate: dateInfo.shortDate,
        items: [],
      };
      map.set(dateInfo.dayKey, group);
    }
    group.items.push({ event, dateInfo });
  }

  return Array.from(map.values());
}

function TimelineEventItem({
  event,
  dateInfo,
}: {
  event: TimelineRow;
  dateInfo: ParsedDateInfo;
}) {
  const [expanded, setExpanded] = useState(false);
  const meta = kindMeta[event.kind] ?? kindMeta.event;
  const Icon = meta.icon;
  const description = event.description || '';
  const isLong = description.length > DESCRIPTION_PREVIEW_LIMIT;
  const displayDescription =
    isLong && !expanded ? `${description.slice(0, DESCRIPTION_PREVIEW_LIMIT).trimEnd()}…` : description;

  return (
    <li className="relative grid grid-cols-[28px_minmax(0,1fr)] items-start gap-3 sm:grid-cols-[84px_28px_minmax(0,1fr)] sm:gap-4">
      {/* Desktop time / date column aligned left of spine */}
      <div className="hidden pt-1.5 text-right sm:block">
        <span className="block text-xs font-medium tabular-nums text-[#A8B4D6]">
          {dateInfo.timeLabel ?? dateInfo.shortDate}
        </span>
      </div>

      {/* Centered event node on vertical spine */}
      <div className="relative z-10 flex pt-0.5">
        <span
          className={cn(
            'flex h-7 w-7 shrink-0 items-center justify-center rounded-full border shadow-[0_0_14px_rgba(8,13,32,0.75)]',
            meta.nodeClass
          )}
        >
          <Icon className="h-3.5 w-3.5" />
        </span>
      </div>

      {/* Compact glass event card */}
      <article
        className={cn(
          'glass-subtle rounded-xl px-4 py-3.5 transition-colors hover:border-[rgba(166,77,219,0.45)]',
          meta.accentBorderClass
        )}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className={cn('gap-1 text-[11px] font-medium', meta.badgeClass)}>
            <Icon className="h-3 w-3" />
            {meta.label}
          </Badge>

          <Badge
            variant="secondary"
            className="gap-1 border border-[rgba(201,200,221,0.14)] bg-[rgba(25,30,65,0.55)] text-[11px] text-[#A8B4D6]"
          >
            <FolderKanban className="h-3 w-3 text-[#23D9F5]" />
            {event.project}
          </Badge>

          <span className="ml-auto flex items-center gap-1 text-[11px] tabular-nums text-[#7885A8]">
            <CalendarClock className="h-3 w-3 sm:hidden" />
            <span className="sm:hidden">
              {dateInfo.shortDate}
              {dateInfo.timeLabel ? ` · ${dateInfo.timeLabel}` : ''}
            </span>
          </span>
        </div>

        <h3 className="mt-2 text-sm font-semibold leading-snug text-[#F4F3FF]">{event.title}</h3>

        {description && (
          <div className="mt-1">
            <p className="text-xs leading-relaxed text-[#A8B4D6] sm:text-[13px]">
              {displayDescription}
            </p>
            {isLong && (
              <button
                type="button"
                onClick={() => setExpanded((prev) => !prev)}
                className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-[#B78AE8] transition-colors hover:text-[#23D9F5]"
              >
                {expanded ? (
                  <>
                    Show less <ChevronUp className="h-3 w-3" />
                  </>
                ) : (
                  <>
                    Read full details <ChevronDown className="h-3 w-3" />
                  </>
                )}
              </button>
            )}
          </div>
        )}

        {event.participants.length > 0 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[rgba(201,200,221,0.10)] pt-2">
            <span className="inline-flex items-center gap-1 text-[11px] text-[#7885A8]">
              <Users className="h-3 w-3" /> Participants:
            </span>
            {event.participants.map((person) => (
              <span
                key={person}
                className="rounded-md border border-[rgba(201,200,221,0.14)] bg-[rgba(12,18,41,0.60)] px-2 py-0.5 text-[11px] text-[#A8B4D6]"
              >
                {person}
              </span>
            ))}
          </div>
        )}
      </article>
    </li>
  );
}

export default function TimelinePage() {
  const { user } = useAuth();
  const [events, setEvents] = useState<TimelineRow[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [projectFilter, setProjectFilter] = useState('ALL');
  const [kindFilter, setKindFilter] = useState<KindFilter>('ALL');
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create Report / Meeting Transcript / Document Upload dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [entryMode, setEntryMode] = useState<'text' | 'files'>('text');
  const [projectId, setProjectId] = useState('');
  const [reportType, setReportType] = useState<'report' | 'project_update' | 'meeting_transcript'>(
    'meeting_transcript'
  );
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [participantsText, setParticipantsText] = useState('');
  const [fileQueue, setFileQueue] = useState<UploadQueueItem[]>([]);
  const [saving, setSaving] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [timelineNotice, setTimelineNotice] = useState<string | null>(null);
  const timelineFileInputRef = useRef<HTMLInputElement | null>(null);
  const timelineFolderInputRef = useRef<HTMLInputElement | null>(null);

  const loadTimeline = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [tlRes, projRes] = await Promise.all([
        fetch(`/api/timeline?projectId=${encodeURIComponent(projectFilter)}`, {
          cache: 'no-store',
        }),
        fetch('/api/projects', { cache: 'no-store' }),
      ]);
      const tlData = await tlRes.json().catch(() => ({}));
      const projData = await projRes.json().catch(() => ({}));
      if (!tlRes.ok) throw new Error(tlData.error || tlData.detail || 'Failed to load timeline.');
      setEvents(tlData.events ?? []);
      const projs: ProjectOption[] = projData.projects ?? [];
      setProjects(projs);
      if (projs.length > 0) {
        setProjectId((prev) =>
          prev && projs.some((p) => p.id === prev) ? prev : projs[0].id
        );
      } else {
        setProjectId('');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load timeline.');
    } finally {
      setLoading(false);
    }
  }, [projectFilter]);

  useEffect(() => {
    if (user) loadTimeline();
  }, [user, loadTimeline]);

  const handleTimelineFileSelection = (files: FileList | null) => {
    setDialogError(null);
    if (!files || files.length === 0) return;
    const queue = buildUploadQueueFromFileList(files);
    if (queue.length === 0) {
      setFileQueue([]);
      setDialogError('No files found in the selected folder or file list.');
      return;
    }
    setFileQueue(queue);
    const pending = queue.filter((q) => q.status === 'pending');
    if (pending.length === 1 && queue.length === 1 && !title.trim()) {
      setTitle(pending[0].title);
    } else if (pending.length > 1) {
      setTitle('');
    }
    if (pending.length === 0) {
      setDialogError('No supported files selected. Allowed: pdf, docx, txt, md, csv, json.');
    }
  };

  const resetTimelineFiles = () => {
    setFileQueue([]);
    setDialogError(null);
    if (timelineFileInputRef.current) timelineFileInputRef.current.value = '';
    if (timelineFolderInputRef.current) timelineFolderInputRef.current.value = '';
  };

  const handleCreateReport = async (submissionStatus: 'DRAFT' | 'SUBMITTED') => {
    const participants = participantsText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    if (entryMode === 'files') {
      if (!projectId) {
        setDialogError('Please select a project.');
        return;
      }
      const actionable = fileQueue.filter((q) => q.status === 'pending' || q.status === 'failed');
      if (actionable.length === 0) {
        setDialogError('Select at least one valid document or folder to upload.');
        return;
      }
      setSaving(true);
      setErrorMsg(null);
      setDialogError(null);
      setTimelineNotice(null);

      let uploadedCount = 0;
      let duplicateCount = 0;
      let failedCount = 0;
      const isSingleCustom = fileQueue.length === 1 && actionable.length === 1;
      const mappedCategory = reportType === 'meeting_transcript' ? 'Meeting Transcript' : 'Project Report';

      for (const item of actionable) {
        setFileQueue((prev) =>
          prev.map((q) => (q.id === item.id ? { ...q, status: 'uploading', message: 'Uploading to Knowledge Memory…' } : q))
        );
        try {
          const res = await uploadDocumentToKnowledgeMemory({
            file: item.file,
            projectId,
            title: isSingleCustom ? title.trim() || item.title : item.title,
            category: mappedCategory,
            summary: isSingleCustom ? body.trim() : '',
            submissionStatus,
            submissionType: reportType,
            relativePath: item.relativePath,
            sourcePage: 'timeline',
            participants,
          });
          if (res.duplicate && !res.requeued) {
            duplicateCount += 1;
            setFileQueue((prev) =>
              prev.map((q) =>
                q.id === item.id
                  ? {
                      ...q,
                      status: 'duplicate',
                      documentId: res.id,
                      message: res.message || 'Already indexed in Knowledge Memory.',
                    }
                  : q
              )
            );
          } else {
            uploadedCount += 1;
            setFileQueue((prev) =>
              prev.map((q) =>
                q.id === item.id
                  ? {
                      ...q,
                      status: 'queued',
                      documentId: res.id,
                      message: res.requeued
                        ? 'Re-queued failed document.'
                        : 'Added to Timeline & Knowledge Memory.',
                    }
                  : q
              )
            );
          }
        } catch (err) {
          failedCount += 1;
          const msg = err instanceof Error ? err.message : 'Upload failed.';
          setFileQueue((prev) =>
            prev.map((q) => (q.id === item.id ? { ...q, status: 'failed', message: msg } : q))
          );
        }
      }

      setSaving(false);
      await loadTimeline();
      const skippedCount = fileQueue.filter((q) => q.status === 'skipped').length;
      const parts: string[] = [];
      if (uploadedCount > 0) parts.push(`${uploadedCount} uploaded to Timeline & Knowledge Memory`);
      if (duplicateCount > 0) parts.push(`${duplicateCount} duplicate skipped`);
      if (skippedCount > 0) parts.push(`${skippedCount} unsupported skipped`);
      if (failedCount > 0) parts.push(`${failedCount} failed`);
      if (parts.length > 0) setTimelineNotice(parts.join(' · '));

      if (failedCount === 0 && skippedCount === 0 && duplicateCount === 0 && uploadedCount > 0) {
        setTitle('');
        setBody('');
        setParticipantsText('');
        resetTimelineFiles();
        setCreateOpen(false);
      } else if (failedCount > 0) {
        setDialogError('One or more files failed to upload. Review details below and retry failed items.');
      }
      return;
    }

    if (!projectId || !title.trim() || !body.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    setDialogError(null);
    setTimelineNotice(null);
    try {
      const res = await fetch('/api/reports', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectId,
          reportType,
          title,
          body,
          participants,
          submissionStatus,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, 'Failed to save entry.'));
      setTimelineNotice(
        data.duplicate
          ? 'Linked existing Knowledge Memory document to Timeline.'
          : 'Saved entry and queued Knowledge Memory ingestion.'
      );
      setTitle('');
      setBody('');
      setParticipantsText('');
      setCreateOpen(false);
      await loadTimeline();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Create failed.';
      setDialogError(msg);
      setErrorMsg(msg);
    } finally {
      setSaving(false);
    }
  };

  const kindCounts = useMemo(() => {
    const counts: Record<TimelineRow['kind'], number> = {
      decision: 0,
      solution: 0,
      incident: 0,
      milestone: 0,
      discussion: 0,
      update: 0,
      event: 0,
    };
    for (const ev of events) {
      if (ev.kind in counts) {
        counts[ev.kind] += 1;
      }
    }
    return counts;
  }, [events]);

  const filteredEvents = useMemo(() => {
    if (kindFilter === 'ALL') return events;
    return events.filter((ev) => ev.kind === kindFilter);
  }, [events, kindFilter]);

  const dateGroups = useMemo(() => groupEventsByDate(filteredEvents), [filteredEvents]);

  const activeProjectName =
    projectFilter === 'ALL'
      ? 'All authorized projects'
      : projects.find((p) => p.id === projectFilter)?.name || 'Selected project';

  return (
    <div className="w-full space-y-5">
      <PageHeader
        className="mb-0"
        title="Organizational Timeline"
        description="Chronological activity stream of project decisions, reports, meeting transcripts, updates, and incidents."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Select value={projectFilter} onValueChange={setProjectFilter}>
              <SelectTrigger className="w-[210px]" aria-label="Filter timeline by project">
                <SelectValue />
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

            <Dialog
              open={createOpen}
              onOpenChange={(open) => {
                setCreateOpen(open);
                if (!open) setDialogError(null);
              }}
            >
              <DialogTrigger asChild>
                <Button size="sm" disabled={projects.length === 0}>
                  <Plus className="mr-2 h-4 w-4" /> Add Report / Document
                </Button>
              </DialogTrigger>
              <DialogContent className="max-w-lg">
                <DialogHeader>
                  <DialogTitle>Insert report, transcript, or document</DialogTitle>
                  <DialogDescription>
                    Writes directly into Knowledge Memory, Timeline, and tracked submissions.
                  </DialogDescription>
                </DialogHeader>
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-2 rounded-lg border border-border/60 bg-secondary/25 p-1">
                    <button
                      type="button"
                      onClick={() => {
                        setEntryMode('text');
                        setDialogError(null);
                      }}
                      className={cn(
                        'rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
                        entryMode === 'text'
                          ? 'bg-primary text-primary-foreground shadow-sm'
                          : 'text-muted-foreground hover:text-foreground'
                      )}
                    >
                      Write report / transcript
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEntryMode('files');
                        setDialogError(null);
                      }}
                      className={cn(
                        'rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
                        entryMode === 'files'
                          ? 'bg-primary text-primary-foreground shadow-sm'
                          : 'text-muted-foreground hover:text-foreground'
                      )}
                    >
                      Upload document / folder
                    </button>
                  </div>
                  {dialogError && (
                    <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
                      <AlertCircle className="h-4 w-4" />
                      <AlertDescription className="text-xs">{dialogError}</AlertDescription>
                    </Alert>
                  )}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label>Project</Label>
                      <Select value={projectId} onValueChange={setProjectId}>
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
                      <Label>Entry type</Label>
                      <Select
                        value={reportType}
                        onValueChange={(v) =>
                          setReportType(v as 'report' | 'project_update' | 'meeting_transcript')
                        }
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="meeting_transcript">Meeting Transcript</SelectItem>
                          <SelectItem value="report">Report</SelectItem>
                          <SelectItem value="project_update">Project Update</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                  {entryMode === 'text' ? (
                    <>
                      <div className="space-y-1.5">
                        <Label>Title</Label>
                        <Input
                          value={title}
                          onChange={(e) => setTitle(e.target.value)}
                          placeholder="e.g. Atlas Architecture Sync — Dec 5"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Participants (comma-separated)</Label>
                        <Input
                          value={participantsText}
                          onChange={(e) => setParticipantsText(e.target.value)}
                          placeholder="Maya Lindqvist, Daniel Okafor"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Notes / Transcript body</Label>
                        <Textarea
                          rows={5}
                          value={body}
                          onChange={(e) => setBody(e.target.value)}
                          placeholder="Minimum 10 characters…"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          disabled={saving || !projectId || !title.trim() || !body.trim()}
                          onClick={() => handleCreateReport('DRAFT')}
                        >
                          Save draft
                        </Button>
                        <Button
                          type="button"
                          disabled={saving || !projectId || !title.trim() || !body.trim()}
                          onClick={() => handleCreateReport('SUBMITTED')}
                        >
                          {saving ? 'Submitting…' : 'Submit entry'}
                        </Button>
                      </div>
                    </>
                  ) : (
                    <>
                      {fileQueue.filter((q) => q.status !== 'skipped').length <= 1 && (
                        <div className="space-y-1.5">
                          <Label>Document title (optional for multi-file/folder)</Label>
                          <Input
                            value={title}
                            onChange={(e) => setTitle(e.target.value)}
                            placeholder="Auto-filled from filename if blank"
                          />
                        </div>
                      )}
                      <div className="space-y-1.5">
                        <Label>Participants (optional, comma-separated)</Label>
                        <Input
                          value={participantsText}
                          onChange={(e) => setParticipantsText(e.target.value)}
                          placeholder="Maya Lindqvist, Daniel Okafor"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Documents or folder (PDF, DOCX, TXT, MD, CSV, JSON · max 25 MB)</Label>
                        <div className="glass-subtle flex flex-col items-center justify-center rounded-xl border-dashed border-[rgba(183,138,232,0.35)] px-4 py-4 text-center">
                          <UploadCloud className="h-5 w-5 text-primary" />
                          <input
                            ref={timelineFileInputRef}
                            type="file"
                            multiple
                            accept={ALLOWED_FILE_INPUT_ACCEPT}
                            className="sr-only"
                            onChange={(e) => handleTimelineFileSelection(e.target.files)}
                          />
                          <input
                            ref={(el) => {
                              timelineFolderInputRef.current = el;
                              if (el) {
                                el.setAttribute('webkitdirectory', '');
                                el.setAttribute('directory', '');
                              }
                            }}
                            type="file"
                            multiple
                            className="sr-only"
                            onChange={(e) => handleTimelineFileSelection(e.target.files)}
                          />
                          <div className="mt-2.5 flex flex-wrap items-center justify-center gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={saving}
                              onClick={() => timelineFileInputRef.current?.click()}
                            >
                              <FileText className="mr-1.5 h-3.5 w-3.5" /> Select file(s)
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={saving}
                              onClick={() => timelineFolderInputRef.current?.click()}
                            >
                              <FolderUp className="mr-1.5 h-3.5 w-3.5" /> Select folder
                            </Button>
                          </div>
                        </div>
                      </div>
                      {fileQueue.length > 0 && (
                        <div className="space-y-2 rounded-xl border border-border/70 bg-secondary/20 p-3">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-medium text-foreground">
                              Queue ({fileQueue.length} {fileQueue.length === 1 ? 'file' : 'files'})
                            </span>
                            {!saving && (
                              <button
                                type="button"
                                onClick={resetTimelineFiles}
                                className="text-[11px] text-muted-foreground hover:text-foreground"
                              >
                                Clear
                              </button>
                            )}
                          </div>
                          <ul className="max-h-36 space-y-1.5 overflow-y-auto pr-1 text-xs">
                            {fileQueue.map((item) => (
                              <li
                                key={item.id}
                                className="flex items-start justify-between gap-2 rounded-lg border border-border/50 bg-background/40 px-2.5 py-1.5"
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
                      <div className="flex justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          disabled={
                            saving ||
                            fileQueue.filter((q) => q.status === 'pending' || q.status === 'failed').length === 0
                          }
                          onClick={() => handleCreateReport('DRAFT')}
                        >
                          Save draft
                        </Button>
                        <Button
                          type="button"
                          disabled={
                            saving ||
                            fileQueue.filter((q) => q.status === 'pending' || q.status === 'failed').length === 0
                          }
                          onClick={() => handleCreateReport('SUBMITTED')}
                        >
                          {saving
                            ? 'Uploading…'
                            : fileQueue.some((q) => q.status === 'failed')
                              ? 'Retry failed'
                              : 'Upload & insert'}
                        </Button>
                      </div>
                    </>
                  )}
                </div>
              </DialogContent>
            </Dialog>
          </div>
        }
      />

      {timelineNotice && (
        <Alert className="border-accent/40 bg-accent/10">
          <CheckCircle2 className="h-4 w-4 text-accent" />
          <AlertDescription className="text-xs text-foreground">{timelineNotice}</AlertDescription>
        </Alert>
      )}

      {errorMsg && (
        <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span>{errorMsg}</span>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={loadTimeline}
              className="h-7 px-2.5 text-xs"
            >
              <RefreshCw className="mr-1.5 h-3 w-3" /> Retry
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Compact metric strip */}
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Timeline Events
            </p>
            <Calendar className="h-4 w-4 text-[#23D9F5]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : events.length}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-[#7885A8]">{activeProjectName}</p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Decisions &amp; Solutions
            </p>
            <CheckCircle2 className="h-4 w-4 text-warning" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : kindCounts.decision + kindCounts.solution}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            {loading
              ? 'Loading…'
              : `${kindCounts.decision} decisions · ${kindCounts.solution} solutions`}
          </p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Reports &amp; Discussions
            </p>
            <MessageSquare className="h-4 w-4 text-[#B78AE8]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading
              ? '—'
              : kindCounts.milestone + kindCounts.discussion + kindCounts.update}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            {loading
              ? 'Loading…'
              : `${kindCounts.milestone} reports · ${kindCounts.discussion} transcripts · ${kindCounts.update} updates`}
          </p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Incidents &amp; Key Events
            </p>
            <ShieldAlert className="h-4 w-4 text-destructive" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : kindCounts.incident + kindCounts.event}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            {loading
              ? 'Loading…'
              : `${kindCounts.incident} incidents · ${kindCounts.event} key events`}
          </p>
        </div>
      </div>

      {/* Main chronological feed */}
      <SectionCard
        title={`${filteredEvents.length} chronological ${filteredEvents.length === 1 ? 'entry' : 'entries'}`}
        description={`${activeProjectName} · Grouped by date, newest first.`}
        action={
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setKindFilter('ALL')}
              className={cn(
                'rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors',
                kindFilter === 'ALL'
                  ? 'border-[rgba(183,138,232,0.5)] bg-[rgba(140,55,182,0.24)] text-[#F4F3FF]'
                  : 'border-[rgba(201,200,221,0.16)] bg-[rgba(25,30,65,0.45)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
              )}
            >
              All ({events.length})
            </button>
            {KIND_FILTER_ORDER.filter((k) => kindCounts[k] > 0 || kindFilter === k).map((k) => {
              const cfg = kindMeta[k];
              const active = kindFilter === k;
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKindFilter(active ? 'ALL' : k)}
                  className={cn(
                    'rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors',
                    active
                      ? 'border-[rgba(183,138,232,0.5)] bg-[rgba(140,55,182,0.24)] text-[#F4F3FF]'
                      : 'border-[rgba(201,200,221,0.16)] bg-[rgba(25,30,65,0.45)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
                  )}
                >
                  {cfg.shortLabel} ({kindCounts[k]})
                </button>
              );
            })}
          </div>
        }
      >
        {loading ? (
          <div className="space-y-4 py-2" aria-busy="true" aria-label="Loading timeline">
            {[1, 2, 3].map((row) => (
              <div
                key={row}
                className="grid grid-cols-[28px_minmax(0,1fr)] gap-3 sm:grid-cols-[84px_28px_minmax(0,1fr)] sm:gap-4"
              >
                <div className="hidden h-4 rounded bg-[rgba(201,200,221,0.08)] sm:block" />
                <div className="h-7 w-7 rounded-full border border-[rgba(201,200,221,0.14)] bg-[rgba(25,30,65,0.55)]" />
                <div className="glass-subtle h-24 animate-pulse rounded-xl p-4" />
              </div>
            ))}
          </div>
        ) : filteredEvents.length === 0 ? (
          events.length === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No timeline events yet"
              description="Record a meeting transcript, report, project update, decision, or problem to populate the timeline."
            />
          ) : (
            <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[rgba(201,200,221,0.2)] glass-subtle px-6 py-10 text-center">
              <CalendarClock className="h-6 w-6 text-[#B78AE8]" />
              <p className="mt-3 text-sm font-medium text-[#F4F3FF]">
                No {kindMeta[kindFilter as TimelineRow['kind']].shortLabel.toLowerCase()} in this view
              </p>
              <p className="mt-1 text-xs text-[#A8B4D6]">
                Switch back to all event types or choose another project filter.
              </p>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setKindFilter('ALL')}
                className="mt-4"
              >
                Show all {events.length} events
              </Button>
            </div>
          )
        ) : (
          <div className="space-y-8">
            {dateGroups.map((group) => (
              <section key={group.dayKey} aria-label={group.dayHeading} className="space-y-4">
                {/* Date group header */}
                <div className="flex items-center gap-3">
                  <div className="inline-flex items-center gap-2 rounded-full border border-[rgba(183,138,232,0.3)] bg-[rgba(140,55,182,0.14)] px-3 py-1">
                    <Calendar className="h-3.5 w-3.5 text-[#B78AE8]" />
                    <span className="text-xs font-semibold text-[#F4F3FF]">{group.dayHeading}</span>
                  </div>
                  <div className="h-px flex-1 bg-[rgba(201,200,221,0.12)]" />
                  <span className="text-[11px] font-medium tabular-nums text-[#7885A8]">
                    {group.items.length} {group.items.length === 1 ? 'event' : 'events'}
                  </span>
                </div>

                {/* Vertical timeline spine + items */}
                <ol className="relative space-y-3.5">
                  <span
                    aria-hidden="true"
                    className="pointer-events-none absolute bottom-3 left-[13.5px] top-3 w-px bg-[rgba(201,200,221,0.18)] sm:left-[113.5px]"
                  />
                  {group.items.map(({ event, dateInfo }) => (
                    <TimelineEventItem key={event.id} event={event} dateInfo={dateInfo} />
                  ))}
                </ol>
              </section>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
