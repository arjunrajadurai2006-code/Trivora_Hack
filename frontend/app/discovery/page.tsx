'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  Eye,
  FileText,
  FolderKanban,
  GitCompare,
  History,
  Info,
  Lightbulb,
  Loader2,
  Radar,
  RefreshCw,
  X,
} from 'lucide-react';
import { PageHeader } from '@/components/layout/page-header';
import { EmptyState } from '@/components/layout/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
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
import { extractApiError } from '@/lib/upload';
import { cn } from '@/lib/utils';

interface ProjectOption {
  id: string;
  name: string;
}

interface DiscoveryAlertRow {
  id: string;
  project_id: string;
  trigger_type?: string;
  historical_project_name?: string;
  historical_problem?: string;
  original_document_id?: string | null;
  current_issue: string;
  historical_solution: string;
  historical_source: string;
  historical_date: string;
  similarity: number;
  rationale: string;
  recommendation: string;
  uncertainty_note?: string;
  contradiction_note?: string | null;
  match_kind?: 'forgotten_solution' | 'contradiction' | 'outdated_record';
  supporting_excerpts?: string[];
  status: 'new' | 'reviewed' | 'dismissed';
  created_at: string;
  projects: { id: string; name: string } | null;
}

type StatusFilter = 'all' | 'new' | 'reviewed' | 'dismissed';

function similarityBadgeClass(score: number): string {
  if (score >= 90) return 'border-success/40 bg-success/10 text-success';
  if (score >= 80) return 'border-[rgba(35,217,245,0.4)] bg-[rgba(35,217,245,0.1)] text-[#78E8F5]';
  return 'border-[rgba(183,138,232,0.4)] bg-[rgba(140,55,182,0.14)] text-[#D6BAFF]';
}

function statusMeta(status: DiscoveryAlertRow['status']): { label: string; badgeClass: string } {
  if (status === 'new') {
    return { label: 'Open', badgeClass: 'border-warning/40 bg-warning/10 text-warning' };
  }
  if (status === 'reviewed') {
    return { label: 'Reviewed', badgeClass: 'border-success/40 bg-success/10 text-success' };
  }
  return {
    label: 'Dismissed',
    badgeClass: 'border-[rgba(201,200,221,0.2)] bg-[rgba(25,30,65,0.5)] text-[#A8B4D6]',
  };
}

function formatDate(raw: string): string {
  if (!raw) return 'Date unavailable';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export default function DiscoveryPage() {
  const { user } = useAuth();
  const [alerts, setAlerts] = useState<DiscoveryAlertRow[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [expanded, setExpanded] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  // Scan dialog state
  const [scanOpen, setScanOpen] = useState(false);
  const [scanProjectId, setScanProjectId] = useState('');
  const [scanTitle, setScanTitle] = useState('');
  const [scanDesc, setScanDesc] = useState('');
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);
  const [scanInfo, setScanInfo] = useState<string | null>(null);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [alertRes, projRes] = await Promise.all([
        fetch('/api/discoveries', { cache: 'no-store' }),
        fetch('/api/projects', { cache: 'no-store' }),
      ]);
      const alertData = await alertRes.json().catch(() => ({}));
      const projData = await projRes.json().catch(() => ({}));
      if (!alertRes.ok) {
        throw new Error(alertData.error || alertData.detail || 'Failed to load discovery alerts.');
      }
      const loadedAlerts: DiscoveryAlertRow[] = alertData.alerts ?? [];
      setAlerts(loadedAlerts);
      if (loadedAlerts.length > 0) {
        setExpanded((prev) =>
          prev && loadedAlerts.some((a) => a.id === prev) ? prev : loadedAlerts[0].id
        );
      }
      const projs: ProjectOption[] = projData.projects ?? [];
      setProjects(projs);
      if (projs.length > 0) {
        setScanProjectId((prev) =>
          prev && projs.some((p) => p.id === prev) ? prev : projs[0].id
        );
      } else {
        setScanProjectId('');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load discovery alerts.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user) loadAlerts();
  }, [user, loadAlerts]);

  const updateAlertStatus = async (id: string, status: 'reviewed' | 'dismissed') => {
    setErrorMsg(null);
    setUpdatingId(id);
    try {
      const res = await fetch(`/api/discoveries/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Failed to update alert.');
      setAlerts((prev) => prev.map((a) => (a.id === id ? data.alert : a)));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Status update failed.');
    } finally {
      setUpdatingId(null);
    }
  };

  const handleRunScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setScanError(null);
    const activeProjectId =
      scanProjectId && projects.some((p) => p.id === scanProjectId)
        ? scanProjectId
        : projects[0]?.id || '';
    if (!activeProjectId) {
      setScanError('Please select a valid project.');
      return;
    }
    if (scanTitle.trim().length < 2) {
      setScanError('Issue title must be at least 2 characters.');
      return;
    }
    if (scanDesc.trim().length < 10) {
      setScanError('Technical description must be at least 10 characters so similarity matching has enough context.');
      return;
    }
    setScanning(true);
    setErrorMsg(null);
    setScanInfo(null);
    try {
      const res = await fetch('/api/discoveries/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectId: activeProjectId,
          title: scanTitle.trim(),
          description: scanDesc.trim(),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, 'Discovery scan failed.'));
      const sum = data.summary;
      setScanInfo(
        sum?.skippedReason
          ? sum.skippedReason
          : `Scan complete: evaluated ${sum?.candidatesEvaluated ?? 0} candidate(s) and surfaced ${sum?.alertsCreated ?? 0} new recommendation(s) for review.`
      );
      setScanTitle('');
      setScanDesc('');
      setScanOpen(false);
      await loadAlerts();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Discovery scan failed.';
      setScanError(msg);
      setErrorMsg(msg);
    } finally {
      setScanning(false);
    }
  };

  const handleDownloadOriginal = async (docId: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/documents/${docId}/download`, { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Unable to download source document.');
      window.open(data.url, '_blank', 'noopener,noreferrer');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Download failed.');
    }
  };

  const openCount = useMemo(() => alerts.filter((a) => a.status === 'new').length, [alerts]);
  const reviewedCount = useMemo(() => alerts.filter((a) => a.status === 'reviewed').length, [alerts]);
  const dismissedCount = useMemo(() => alerts.filter((a) => a.status === 'dismissed').length, [alerts]);
  const strongestMatch = useMemo(
    () => (alerts.length > 0 ? Math.max(...alerts.map((a) => a.similarity)) : 0),
    [alerts]
  );

  const visibleAlerts = useMemo(() => {
    if (statusFilter === 'all') return alerts;
    return alerts.filter((a) => a.status === statusFilter);
  }, [alerts, statusFilter]);

  return (
    <div className="w-full space-y-5">
      <PageHeader
        className="mb-0"
        title="Forgotten Knowledge Discovery"
        description="Find relevant historical knowledge that may help solve a current project problem."
        actions={
          <Dialog
            open={scanOpen}
            onOpenChange={(open) => {
              setScanOpen(open);
              if (!open) setScanError(null);
            }}
          >
            <DialogTrigger asChild>
              <Button size="sm" disabled={projects.length === 0}>
                <Radar className="mr-2 h-4 w-4" /> Scan for Historical Knowledge
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader>
                <DialogTitle>Scan for Historical Knowledge</DialogTitle>
                <DialogDescription>
                  Describe a current project problem to search historical decisions, solutions, and documents for relevant recommendations.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleRunScan} className="space-y-4">
                {scanError && (
                  <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
                    <AlertCircle className="h-4 w-4" />
                    <AlertDescription className="text-xs">{scanError}</AlertDescription>
                  </Alert>
                )}
                <div className="space-y-1.5">
                  <Label>Current project</Label>
                  <Select value={scanProjectId} onValueChange={setScanProjectId}>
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
                  <Label>Current issue title</Label>
                  <Input
                    value={scanTitle}
                    onChange={(e) => setScanTitle(e.target.value)}
                    placeholder="e.g. Intermittent offline write loss on mobile client"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Technical description</Label>
                  <Textarea
                    rows={4}
                    value={scanDesc}
                    onChange={(e) => setScanDesc(e.target.value)}
                    placeholder="Describe symptoms, error logs, or technical constraints…"
                    required
                  />
                </div>
                <Button type="submit" className="w-full" disabled={scanning}>
                  {scanning ? (
                    <>
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Running scan…
                    </>
                  ) : (
                    'Run scan'
                  )}
                </Button>
              </form>
            </DialogContent>
          </Dialog>
        }
      />

      {scanInfo && (
        <Alert className="border-[rgba(35,217,245,0.4)] bg-[rgba(35,217,245,0.08)] text-[#78E8F5]">
          <Info className="h-4 w-4" />
          <AlertDescription className="text-xs">{scanInfo}</AlertDescription>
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
              onClick={loadAlerts}
              className="h-7 px-2.5 text-xs"
            >
              <RefreshCw className="mr-1.5 h-3 w-3" /> Retry
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* 3 Compact Summary Metrics */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
        <div className="glass-card glass-card-interactive p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Open Alerts
            </p>
            <AlertTriangle className="h-4 w-4 text-warning" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : openCount}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">Awaiting human review</p>
        </div>

        <div className="glass-card glass-card-interactive p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Reviewed Alerts
            </p>
            <CheckCircle2 className="h-4 w-4 text-success" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : reviewedCount}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">Evaluated by team members</p>
        </div>

        <div className="glass-card glass-card-interactive p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Strongest Historical Match
            </p>
            <History className="h-4 w-4 text-[#23D9F5]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : `${strongestMatch}%`}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">Highest semantic match score</p>
        </div>
      </div>

      {/* Status Filter + Human Review Note */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { key: 'all', label: `All (${alerts.length})` },
              { key: 'new', label: `Open (${openCount})` },
              { key: 'reviewed', label: `Reviewed (${reviewedCount})` },
              { key: 'dismissed', label: `Dismissed (${dismissedCount})` },
            ] as { key: StatusFilter; label: string }[]
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setStatusFilter(tab.key)}
              className={cn(
                'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                statusFilter === tab.key
                  ? 'border-[rgba(183,138,232,0.5)] bg-[rgba(140,55,182,0.24)] text-[#F4F3FF]'
                  : 'border-[rgba(201,200,221,0.16)] bg-[rgba(25,30,65,0.45)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
              )}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <p className="text-[11px] text-[#7885A8]">
          Matches are AI-assisted recommendations for review — always verify original documents.
        </p>
      </div>

      {/* Discovery Results List */}
      <div className="space-y-3.5">
        {loading ? (
          <div className="space-y-3" aria-busy="true" aria-label="Loading discovery alerts">
            {[1, 2, 3].map((i) => (
              <div key={i} className="glass-card h-32 animate-pulse p-5" />
            ))}
          </div>
        ) : alerts.length === 0 ? (
          <EmptyState
            icon={History}
            title="No discovery alerts yet"
            description="Run a scan for historical knowledge or add new project reports to surface relevant past solutions."
          />
        ) : visibleAlerts.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[rgba(201,200,221,0.2)] glass-subtle px-6 py-10 text-center">
            <History className="h-6 w-6 text-[#B78AE8]" />
            <p className="mt-2.5 text-sm font-medium text-[#F4F3FF]">
              No {statusFilter === 'new' ? 'open' : statusFilter} alerts
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setStatusFilter('all')}
              className="mt-3"
            >
              Show all ({alerts.length})
            </Button>
          </div>
        ) : (
          visibleAlerts.map((alert) => (
            <AlertCard
              key={alert.id}
              alert={alert}
              expanded={expanded === alert.id}
              updating={updatingId === alert.id}
              onToggle={() => setExpanded((prev) => (prev === alert.id ? null : alert.id))}
              onReviewed={() => updateAlertStatus(alert.id, 'reviewed')}
              onDismiss={() => updateAlertStatus(alert.id, 'dismissed')}
              onDownloadOriginal={handleDownloadOriginal}
            />
          ))
        )}
      </div>
    </div>
  );
}

function AlertCard({
  alert,
  expanded,
  updating,
  onToggle,
  onReviewed,
  onDismiss,
  onDownloadOriginal,
}: {
  alert: DiscoveryAlertRow;
  expanded: boolean;
  updating: boolean;
  onToggle: () => void;
  onReviewed: () => void;
  onDismiss: () => void;
  onDownloadOriginal: (docId: string) => void;
}) {
  const excerpts = Array.isArray(alert.supporting_excerpts) ? alert.supporting_excerpts : [];
  const statusInfo = statusMeta(alert.status);
  const currentProjectName = alert.projects?.name || 'Current Project';
  const historicalProjectName = alert.historical_project_name || 'Historical Archive';

  return (
    <article
      className={cn(
        'glass-card transition-colors',
        alert.status === 'new' && 'border-l-2 border-l-warning/75'
      )}
    >
      {/* Card Header + Scannable Summary */}
      <button
        type="button"
        onClick={onToggle}
        className="w-full px-5 py-4 text-left"
        aria-expanded={expanded}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className={cn('text-[11px] font-semibold tabular-nums', similarityBadgeClass(alert.similarity))}>
            {alert.similarity}% match
          </Badge>

          <Badge variant="outline" className={cn('text-[10px] font-medium', statusInfo.badgeClass)}>
            {statusInfo.label}
          </Badge>

          {alert.match_kind === 'contradiction' && (
            <Badge variant="outline" className="border-destructive/40 bg-destructive/10 text-[10px] text-destructive">
              <GitCompare className="mr-1 h-3 w-3" /> Possible contradiction
            </Badge>
          )}
          {alert.match_kind === 'outdated_record' && (
            <Badge variant="outline" className="border-warning/40 bg-warning/10 text-[10px] text-warning">
              Older record caveat
            </Badge>
          )}

          <div className="flex flex-wrap items-center gap-1.5 text-xs text-[#A8B4D6]">
            <span className="inline-flex items-center gap-1 font-medium text-[#F4F3FF]">
              <FolderKanban className="h-3.5 w-3.5 text-[#23D9F5]" />
              {currentProjectName}
            </span>
            <ArrowRight className="h-3 w-3 text-[#7885A8]" />
            <span>{historicalProjectName}</span>
          </div>

          <span className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-[#A8B4D6]">
            {expanded ? (
              <>
                Hide details <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                Inspect match <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </span>
        </div>

        {/* Structured Issue -> Historical Solution Preview */}
        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
              Current issue
            </p>
            <p className="mt-1 line-clamp-2 text-sm font-medium leading-snug text-[#F4F3FF]">
              {alert.current_issue}
            </p>
          </div>
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
              Suggested historical solution
            </p>
            <p className="mt-1 line-clamp-2 text-sm leading-snug text-[#D6BAFF]">
              {alert.historical_solution}
            </p>
          </div>
        </div>

        {/* AI Explanation + Source + Progress Bar */}
        <div className="mt-3 space-y-2">
          <p className="line-clamp-2 text-xs leading-relaxed text-[#A8B4D6]">
            <span className="font-medium text-[#F4F3FF]">Why it matched: </span>
            {alert.rationale}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Progress value={alert.similarity} className="h-1.5 min-w-[120px] flex-1" />
            <span className="inline-flex items-center gap-1.5 text-[11px] text-[#7885A8]">
              <FileText className="h-3 w-3 text-[#23D9F5]" />
              Source: <span className="text-[#A8B4D6]">{alert.historical_source}</span>
              <span>· {formatDate(alert.historical_date)}</span>
            </span>
          </div>
        </div>
      </button>

      {/* Expanded Inspection Section */}
      {expanded && (
        <div className="space-y-4 border-t border-[rgba(201,200,221,0.12)] px-5 py-4">
          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
            {/* Explanation & Recommended Check */}
            <div className="glass-subtle space-y-3 rounded-xl p-4">
              <div>
                <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
                  Match explanation
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#F4F3FF] sm:text-[13px]">
                  {alert.rationale}
                </p>
              </div>
              <div className="border-t border-[rgba(201,200,221,0.10)] pt-3">
                <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-[#B78AE8]">
                  <Lightbulb className="h-3.5 w-3.5" /> Recommended next step (verify first)
                </p>
                <p className="mt-1 text-xs leading-relaxed text-[#F4F3FF] sm:text-[13px]">
                  {alert.recommendation}
                </p>
              </div>
            </div>

            {/* Supporting Source Information */}
            <div className="glass-subtle space-y-3 rounded-xl p-4">
              <div>
                <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
                  Supporting source details
                </p>
                <dl className="mt-1.5 space-y-1 text-xs text-[#A8B4D6]">
                  <div className="flex flex-wrap gap-1.5">
                    <dt className="text-[#7885A8]">Source document:</dt>
                    <dd className="font-medium text-[#F4F3FF]">{alert.historical_source}</dd>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <dt className="text-[#7885A8]">Historical project:</dt>
                    <dd>{historicalProjectName}</dd>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <dt className="text-[#7885A8]">Recorded date:</dt>
                    <dd>{formatDate(alert.historical_date)}</dd>
                  </div>
                  {alert.historical_problem && (
                    <div className="pt-1">
                      <dt className="text-[#7885A8]">Historical problem:</dt>
                      <dd className="mt-0.5 text-[#F4F3FF]">{alert.historical_problem}</dd>
                    </div>
                  )}
                </dl>
              </div>

              {excerpts.length > 0 && (
                <div className="border-t border-[rgba(201,200,221,0.10)] pt-2.5">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
                    Source excerpt
                  </p>
                  <ul className="mt-1.5 space-y-1.5">
                    {excerpts.map((ex, idx) => (
                      <li
                        key={idx}
                        className="border-l-2 border-[rgba(183,138,232,0.45)] pl-2.5 text-xs italic text-[#A8B4D6]"
                      >
                        &ldquo;{ex}&rdquo;
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>

          {/* Uncertainty & Contradiction Notice */}
          <div className="space-y-2">
            {alert.contradiction_note && (
              <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive">
                <GitCompare className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  <strong>Conflict / outdated record notice:</strong> {alert.contradiction_note}
                </span>
              </div>
            )}

            <div className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3.5 py-2.5 text-xs text-warning">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>
                <strong>Human verification required:</strong>{' '}
                {alert.uncertainty_note ||
                  'Semantic similarity indicates potential relevance, not a guaranteed root-cause match. Review the original record before applying any historical fix.'}
              </span>
            </div>
          </div>

          {/* Action Bar */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            {alert.status !== 'reviewed' && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={updating}
                onClick={onReviewed}
              >
                <Eye className="mr-1.5 h-3.5 w-3.5" />
                {updating ? 'Saving…' : 'Mark reviewed'}
              </Button>
            )}
            {alert.status !== 'dismissed' && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={updating}
                onClick={onDismiss}
              >
                <X className="mr-1.5 h-3.5 w-3.5" />
                Dismiss
              </Button>
            )}
            {alert.original_document_id && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => onDownloadOriginal(alert.original_document_id!)}
              >
                <Download className="mr-1.5 h-3.5 w-3.5" /> Download original document
              </Button>
            )}
            <span className="ml-auto inline-flex items-center gap-1 text-[11px] text-[#7885A8]">
              <Clock className="h-3 w-3" /> Surfaced {formatDate(alert.created_at)}
            </span>
          </div>
        </div>
      )}
    </article>
  );
}
