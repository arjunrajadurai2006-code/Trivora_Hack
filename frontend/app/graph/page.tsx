'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  Compass,
  Cpu,
  Eye,
  EyeOff,
  FileText,
  FolderKanban,
  GitBranch,
  Info,
  Lightbulb,
  Loader2,
  Maximize2,
  Network,
  Plus,
  Search,
  ShieldAlert,
  User as UserIcon,
  X,
  ZoomIn,
  ZoomOut,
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
import { nodeTypeColor, type GraphNodeType } from '@/lib/demo-data';
import { cn } from '@/lib/utils';

interface GraphNode {
  id: string;
  label: string;
  type: GraphNodeType;
  detail: string;
  meta?: string;
  projectId?: string;
}

interface GraphLink {
  id?: string;
  source: string;
  target: string;
  label?: string;
}

interface ProjectOption {
  id: string;
  name: string;
  description?: string;
}

interface ProblemOption {
  id: string;
  title: string;
  project_id: string;
  severity?: string;
  created_at?: string;
}

interface DecisionRecord {
  id: string;
  title: string;
  project_id: string;
  status?: string;
  created_at?: string;
}

interface SolutionRecord {
  id: string;
  title: string;
  project_id: string;
  verified?: boolean;
  created_at?: string;
}

interface DocumentRecordSummary {
  id: string;
  project_id: string;
  title: string;
  original_filename?: string;
  summary?: string;
  category?: string;
  processing_status?: string;
  knowledge_record_count?: number;
  size_bytes?: number;
  created_at?: string;
  author?: { full_name?: string; email?: string };
  submission?: { status?: string } | null;
}

interface NormalizedRelation {
  key: string;
  rawLink: GraphLink;
  source: GraphNode;
  target: GraphNode;
  relationLabel: string;
  explanation: string;
}

const VIEW_W = 1480;
const VIEW_H = 880;

const nodeRadius: Record<GraphNodeType, number> = {
  project: 26,
  employee: 18,
  document: 20,
  decision: 21,
  problem: 21,
  solution: 21,
  event: 18,
};

const TYPE_META: Record<
  GraphNodeType,
  { label: string; plural: string; icon: React.ElementType; color: string }
> = {
  project: { label: 'Project', plural: 'Projects', icon: FolderKanban, color: nodeTypeColor.project },
  document: { label: 'Document', plural: 'Documents', icon: FileText, color: nodeTypeColor.document },
  decision: { label: 'Decision', plural: 'Decisions', icon: CheckCircle2, color: nodeTypeColor.decision },
  problem: { label: 'Problem', plural: 'Problems', icon: ShieldAlert, color: nodeTypeColor.problem },
  solution: { label: 'Solution', plural: 'Solutions', icon: Lightbulb, color: nodeTypeColor.solution },
  employee: { label: 'Person', plural: 'People', icon: UserIcon, color: nodeTypeColor.employee },
  event: { label: 'Tech / Event', plural: 'Tech & Events', icon: Cpu, color: nodeTypeColor.event },
};

const ENTITY_ORDER: GraphNodeType[] = [
  'project',
  'document',
  'decision',
  'problem',
  'solution',
  'employee',
  'event',
];

function describeLink(
  link: GraphLink,
  source: GraphNode,
  target: GraphNode
): { relationLabel: string; explanation: string } {
  const raw = (link.label || 'related to').trim().toLowerCase();

  if (raw === 'entity mentioned in document') {
    if (source.type === 'document' && target.type === 'project') {
      return {
        relationLabel: 'Belongs to project',
        explanation: `${source.label} is stored and indexed under project ${target.label}.`,
      };
    }
    return {
      relationLabel: 'Mentioned in document',
      explanation: `${source.label} was extracted from or referenced inside document ${target.label}.`,
    };
  }
  if (raw === 'contains document') {
    return {
      relationLabel: 'Contains document',
      explanation: `Project ${source.label} contains indexed document ${target.label}.`,
    };
  }
  if (raw === 'document records decision') {
    return {
      relationLabel: 'Records decision',
      explanation: `Document ${source.label} captures organizational decision "${target.label}".`,
    };
  }
  if (raw === 'project has decision' || raw === 'made decision') {
    return {
      relationLabel: 'Has decision',
      explanation: `Project ${source.label} recorded decision "${target.label}".`,
    };
  }
  if (raw === 'authored decision') {
    return {
      relationLabel: 'Authored decision',
      explanation: `${source.label} authored or approved decision "${target.label}".`,
    };
  }
  if (raw === 'problem has solution') {
    return {
      relationLabel: 'Resolved by',
      explanation: `Problem "${source.label}" is addressed by recorded solution "${target.label}".`,
    };
  }
  if (raw === 'reported problem') {
    return {
      relationLabel: 'Reported problem',
      explanation: `Project ${source.label} logged problem "${target.label}".`,
    };
  }
  if (raw === 'person works on project') {
    return {
      relationLabel: 'Works on project',
      explanation: `${source.label} is associated with project ${target.label}.`,
    };
  }
  if (raw === 'uses technology') {
    return {
      relationLabel: 'Uses technology',
      explanation: `Decision "${source.label}" specifies or references technology ${target.label}.`,
    };
  }

  const formatted = raw.charAt(0).toUpperCase() + raw.slice(1);
  return {
    relationLabel: formatted,
    explanation: `${source.label} → ${formatted.toLowerCase()} → ${target.label}.`,
  };
}

function getClusterAnchors(count: number): { x: number; y: number }[] {
  if (count <= 1) return [{ x: VIEW_W / 2, y: VIEW_H / 2 }];
  if (count === 2) {
    return [
      { x: VIEW_W * 0.31, y: VIEW_H / 2 },
      { x: VIEW_W * 0.69, y: VIEW_H / 2 },
    ];
  }
  if (count === 3) {
    return [
      { x: VIEW_W * 0.5, y: VIEW_H * 0.30 },
      { x: VIEW_W * 0.28, y: VIEW_H * 0.68 },
      { x: VIEW_W * 0.72, y: VIEW_H * 0.68 },
    ];
  }
  if (count === 4) {
    return [
      { x: VIEW_W * 0.30, y: VIEW_H * 0.31 },
      { x: VIEW_W * 0.70, y: VIEW_H * 0.31 },
      { x: VIEW_W * 0.30, y: VIEW_H * 0.70 },
      { x: VIEW_W * 0.70, y: VIEW_H * 0.70 },
    ];
  }
  const anchors: { x: number; y: number }[] = [];
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2 - Math.PI / 2;
    anchors.push({
      x: VIEW_W / 2 + Math.cos(angle) * 460,
      y: VIEW_H / 2 + Math.sin(angle) * 260,
    });
  }
  return anchors;
}

function computeStructuredPositions(
  nodes: GraphNode[],
  links: GraphLink[]
): Record<string, { x: number; y: number }> {
  const result: Record<string, { x: number; y: number }> = {};
  if (nodes.length === 0) return result;

  const byId = new Map(nodes.map((n) => [n.id, n]));
  const projectNodes = nodes.filter((n) => n.type === 'project');
  const projectIds = projectNodes.map((n) => n.id);

  // Map every non-project node to its governing project node (or fallback bucket)
  const clusterMembers = new Map<string, GraphNode[]>();
  for (const pid of projectIds) clusterMembers.set(pid, []);

  // Helper: map external entity.projectId UUID -> matching graph project node ID if present
  const projectIdToGraphNodeId = new Map<string, string>();
  for (const p of projectNodes) {
    if (p.projectId) projectIdToGraphNodeId.set(p.projectId, p.id);
  }

  for (const node of nodes) {
    if (node.type === 'project') continue;
    let ownerGraphId: string | undefined = node.projectId
      ? projectIdToGraphNodeId.get(node.projectId)
      : undefined;

    if (!ownerGraphId) {
      for (const link of links) {
        if (link.source === node.id && byId.get(link.target)?.type === 'project') {
          ownerGraphId = link.target;
          break;
        }
        if (link.target === node.id && byId.get(link.source)?.type === 'project') {
          ownerGraphId = link.source;
          break;
        }
      }
    }

    const bucketKey = ownerGraphId ?? (node.projectId ? `proj:${node.projectId}` : '__org__');
    if (!clusterMembers.has(bucketKey)) clusterMembers.set(bucketKey, []);
    clusterMembers.get(bucketKey)!.push(node);
  }

  const clusterKeys = Array.from(clusterMembers.keys());
  const anchors = getClusterAnchors(Math.max(1, clusterKeys.length));

  const ringOrder: Record<GraphNodeType, number> = {
    project: 0,
    document: 1,
    employee: 1,
    decision: 2,
    problem: 2,
    solution: 3,
    event: 3,
  };

  clusterKeys.forEach((key, cIdx) => {
    const center = anchors[cIdx % anchors.length];
    if (byId.has(key)) {
      result[key] = { x: center.x, y: center.y };
    }

    const members = [...(clusterMembers.get(key) ?? [])].sort(
      (a, b) => ringOrder[a.type] - ringOrder[b.type] || a.label.localeCompare(b.label)
    );

    const inner = members.filter((m) => ringOrder[m.type] === 1);
    const outer = members.filter((m) => ringOrder[m.type] >= 2);
    const baseRadiusInner = members.length > 10 ? 132 : 108;
    const baseRadiusOuter = members.length > 10 ? 245 : 196;

    inner.forEach((m, idx) => {
      const angle = (idx / Math.max(1, inner.length)) * Math.PI * 2 - Math.PI / 2;
      result[m.id] = {
        x: center.x + Math.cos(angle) * baseRadiusInner,
        y: center.y + Math.sin(angle) * (baseRadiusInner * 0.85),
      };
    });

    outer.forEach((m, idx) => {
      const angle = (idx / Math.max(1, outer.length)) * Math.PI * 2 - Math.PI / 3;
      const tier = ringOrder[m.type] === 3 ? 1.12 : 0.96;
      result[m.id] = {
        x: center.x + Math.cos(angle) * baseRadiusOuter * tier,
        y: center.y + Math.sin(angle) * (baseRadiusOuter * 0.82 * tier),
      };
    });
  });

  // Deterministic label-aware bounding-box + radial collision separation
  const allIds = nodes.map((n) => n.id);
  for (let iter = 0; iter < 42; iter += 1) {
    if (iter < 10) {
      for (const link of links) {
        const a = result[link.source];
        const b = result[link.target];
        if (!a || !b) continue;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.hypot(dx, dy) || 1;
        const desired = 155;
        if (dist > desired) {
          const pull = ((dist - desired) / dist) * 0.04;
          if (byId.get(link.source)?.type !== 'project') {
            a.x += dx * pull;
            a.y += dy * pull;
          }
          if (byId.get(link.target)?.type !== 'project') {
            b.x -= dx * pull;
            b.y -= dy * pull;
          }
        }
      }
    }

    // Separate nodes and pill labels cleanly along least-resistance axes
    for (let i = 0; i < allIds.length; i += 1) {
      const idA = allIds[i];
      const nA = byId.get(idA)!;
      const pA = result[idA];
      if (!pA) continue;

      for (let j = i + 1; j < allIds.length; j += 1) {
        const idB = allIds[j];
        const nB = byId.get(idB)!;
        const pB = result[idB];
        if (!pB) continue;

        let dx = pB.x - pA.x;
        let dy = pB.y - pA.y;
        if (Math.abs(dx) < 0.01 && Math.abs(dy) < 0.01) {
          dx = 2.0;
          dy = 1.0;
        }

        // Pill width <= 168px (~152px safe center spacing), vertical height = circle + pill (~74px)
        const minW = 152;
        const minH = nodeRadius[nA.type] + nodeRadius[nB.type] + 44;
        const overlapX = minW - Math.abs(dx);
        const overlapY = minH - Math.abs(dy);

        if (overlapX > 0 && overlapY > 0) {
          const weightA = nA.type === 'project' ? 0.2 : 0.5;
          const weightB = nB.type === 'project' ? 0.2 : 0.5;
          if (overlapX / minW < overlapY / minH) {
            const pushX = (dx >= 0 ? 1 : -1) * overlapX * 0.52;
            pA.x -= pushX * weightA;
            pB.x += pushX * weightB;
          } else {
            const pushY = (dy >= 0 ? 1 : -1) * overlapY * 0.52;
            pA.y -= pushY * weightA;
            pB.y += pushY * weightB;
          }
        }
      }
    }

    // Clamp cleanly within viewBox so pills never clip on edges
    for (const id of allIds) {
      const p = result[id];
      if (!p) continue;
      p.x = Math.max(105, Math.min(VIEW_W - 105, p.x));
      p.y = Math.max(58, Math.min(VIEW_H - 72, p.y));
    }
  }

  for (const id of allIds) {
    if (result[id]) {
      result[id] = { x: Math.round(result[id].x), y: Math.round(result[id].y) };
    }
  }
  return result;
}

function truncateLabel(text: string, maxLen = 20): string {
  return text.length > maxLen ? `${text.slice(0, maxLen - 1).trimEnd()}…` : text;
}

export default function GraphPage() {
  const { user } = useAuth();
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [links, setLinks] = useState<GraphLink[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [problems, setProblems] = useState<ProblemOption[]>([]);
  const [decisions, setDecisions] = useState<DecisionRecord[]>([]);
  const [solutions, setSolutions] = useState<SolutionRecord[]>([]);
  const [documents, setDocuments] = useState<DocumentRecordSummary[]>([]);

  const [activeType, setActiveType] = useState<GraphNodeType | 'all'>('all');
  const [projectFilter, setProjectFilter] = useState<string>('ALL');
  const [relationFilter, setRelationFilter] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [showAllEdgeLabels, setShowAllEdgeLabels] = useState<boolean>(false);

  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [selectedRelationKey, setSelectedRelationKey] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // SVG Pan & Zoom state
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const panDragRef = useRef<{
    dragging: boolean;
    startX: number;
    startY: number;
    origPanX: number;
    origPanY: number;
    moved: boolean;
  }>({ dragging: false, startX: 0, startY: 0, origPanX: 0, origPanY: 0, moved: false });
  const svgRef = useRef<SVGSVGElement | null>(null);

  // Create decision / problem / solution dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [entityKind, setEntityKind] = useState<'decision' | 'problem' | 'solution'>('decision');
  const [projectId, setProjectId] = useState('');
  const [problemId, setProblemId] = useState('NONE');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [severity, setSeverity] = useState<'low' | 'medium' | 'high' | 'critical'>('medium');
  const [saving, setSaving] = useState(false);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [graphRes, projRes, knowledgeRes, docsRes] = await Promise.all([
        fetch('/api/graph', { cache: 'no-store' }),
        fetch('/api/projects', { cache: 'no-store' }),
        fetch('/api/knowledge', { cache: 'no-store' }),
        fetch('/api/documents', { cache: 'no-store' }),
      ]);
      const graphData = await graphRes.json().catch(() => ({}));
      const projData = await projRes.json().catch(() => ({}));
      const knowData = await knowledgeRes.json().catch(() => ({}));
      const docsData = await docsRes.json().catch(() => ({}));
      if (!graphRes.ok) throw new Error(graphData.error || graphData.detail || 'Failed to load knowledge graph.');
      setNodes(graphData.nodes ?? []);
      setLinks(graphData.links ?? []);
      const projs: ProjectOption[] = projData.projects ?? [];
      setProjects(projs);
      if (projs.length > 0) setProjectId((prev) => prev || projs[0].id);
      setProblems(knowData.problems ?? []);
      setDecisions(knowData.decisions ?? []);
      setSolutions(knowData.solutions ?? []);
      setDocuments(docsData.documents ?? []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load knowledge graph.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const paramType = new URLSearchParams(window.location.search).get('type');
    if (
      paramType &&
      ['all', 'project', 'employee', 'document', 'decision', 'problem', 'solution', 'event'].includes(
        paramType
      )
    ) {
      setActiveType(paramType as GraphNodeType | 'all');
    }
  }, []);

  useEffect(() => {
    if (user) loadGraph();
  }, [user, loadGraph]);

  const byId = useMemo(
    () => Object.fromEntries(nodes.map((n) => [n.id, n])) as Record<string, GraphNode>,
    [nodes]
  );

  const projectNameMap = useMemo(
    () => Object.fromEntries(projects.map((p) => [p.id, p.name])) as Record<string, string>,
    [projects]
  );

  const normalizedRelations = useMemo<NormalizedRelation[]>(() => {
    const out: NormalizedRelation[] = [];
    links.forEach((l, idx) => {
      const src = byId[l.source];
      const tgt = byId[l.target];
      if (!src || !tgt) return;
      const { relationLabel, explanation } = describeLink(l, src, tgt);
      out.push({
        key: l.id ?? `${l.source}-${l.target}-${idx}`,
        rawLink: l,
        source: src,
        target: tgt,
        relationLabel,
        explanation,
      });
    });
    return out;
  }, [links, byId]);

  const relationTypeCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of normalizedRelations) {
      counts.set(r.relationLabel, (counts.get(r.relationLabel) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [normalizedRelations]);

  const documentConnectionCount = useMemo(
    () =>
      normalizedRelations.filter(
        (r) => r.source.type === 'document' || r.target.type === 'document'
      ).length,
    [normalizedRelations]
  );

  const docToDocCount = useMemo(
    () =>
      normalizedRelations.filter(
        (r) => r.source.type === 'document' && r.target.type === 'document'
      ).length,
    [normalizedRelations]
  );

  const filteredNodes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return nodes.filter((n) => {
      if (activeType !== 'all' && n.type !== activeType) return false;
      if (projectFilter !== 'ALL') {
        const matchesProjectId = n.projectId === projectFilter;
        const matchesProjectName =
          n.type === 'project' &&
          projectNameMap[projectFilter] &&
          n.label.toLowerCase() === projectNameMap[projectFilter].toLowerCase();
        if (!matchesProjectId && !matchesProjectName) return false;
      }
      if (q) {
        const inLabel = n.label.toLowerCase().includes(q);
        const inDetail = (n.detail || '').toLowerCase().includes(q);
        if (!inLabel && !inDetail) return false;
      }
      return true;
    });
  }, [nodes, activeType, projectFilter, projectNameMap, searchQuery]);

  const positions = useMemo(
    () => computeStructuredPositions(filteredNodes, links),
    [filteredNodes, links]
  );

  const visibleIds = useMemo(() => new Set(filteredNodes.map((n) => n.id)), [filteredNodes]);

  const visibleRelations = useMemo(
    () =>
      normalizedRelations.filter((r) => {
        if (!visibleIds.has(r.source.id) || !visibleIds.has(r.target.id)) return false;
        if (relationFilter !== 'ALL' && r.relationLabel !== relationFilter) return false;
        return true;
      }),
    [normalizedRelations, visibleIds, relationFilter]
  );

  const selectedRelation = useMemo(
    () =>
      selectedRelationKey
        ? normalizedRelations.find((r) => r.key === selectedRelationKey) ?? null
        : null,
    [normalizedRelations, selectedRelationKey]
  );

  const selectedIncoming = useMemo(
    () =>
      selected ? normalizedRelations.filter((r) => r.target.id === selected.id) : [],
    [normalizedRelations, selected]
  );

  const selectedOutgoing = useMemo(
    () =>
      selected ? normalizedRelations.filter((r) => r.source.id === selected.id) : [],
    [normalizedRelations, selected]
  );

  const selectedNeighborIds = useMemo(() => {
    if (!selected) return null;
    const set = new Set<string>();
    for (const r of selectedIncoming) set.add(r.source.id);
    for (const r of selectedOutgoing) set.add(r.target.id);
    return set;
  }, [selected, selectedIncoming, selectedOutgoing]);

  const matchedDetails = useMemo(() => {
    if (!selected) return null;
    const labelLower = selected.label.trim().toLowerCase();
    const projectLabel = selected.projectId ? projectNameMap[selected.projectId] : undefined;

    if (selected.type === 'document') {
      const doc = documents.find(
        (d) =>
          (!selected.projectId || d.project_id === selected.projectId) &&
          ((d.original_filename && d.original_filename.toLowerCase() === labelLower) ||
            d.title.toLowerCase() === labelLower)
      );
      return { projectLabel, doc, decision: null, problem: null, solution: null };
    }
    if (selected.type === 'decision') {
      const decision = decisions.find(
        (d) =>
          (!selected.projectId || d.project_id === selected.projectId) &&
          d.title.toLowerCase() === labelLower
      );
      return { projectLabel, doc: null, decision, problem: null, solution: null };
    }
    if (selected.type === 'problem') {
      const problem = problems.find(
        (p) =>
          (!selected.projectId || p.project_id === selected.projectId) &&
          p.title.toLowerCase() === labelLower
      );
      return { projectLabel, doc: null, decision: null, problem, solution: null };
    }
    if (selected.type === 'solution') {
      const solution = solutions.find(
        (s) =>
          (!selected.projectId || s.project_id === selected.projectId) &&
          s.title.toLowerCase() === labelLower
      );
      return { projectLabel, doc: null, decision: null, problem: null, solution };
    }
    return { projectLabel, doc: null, decision: null, problem: null, solution: null };
  }, [selected, documents, decisions, problems, solutions, projectNameMap]);

  const handleSelectNode = (node: GraphNode) => {
    setSelectedRelationKey(null);
    setSelected((prev) => (prev?.id === node.id ? null : node));
    if (!visibleIds.has(node.id)) {
      setActiveType('all');
      setProjectFilter('ALL');
      setSearchQuery('');
    }
  };

  const handleZoom = (delta: number) => {
    setZoom((prev) => Number(Math.max(0.55, Math.min(2.4, prev + delta)).toFixed(2)));
  };

  const handleFitView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const handleSvgPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const isBackground =
      e.target === svgRef.current ||
      (e.target instanceof Element && e.target.getAttribute('data-bg') === 'true');
    if (!isBackground) return;
    panDragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      origPanX: pan.x,
      origPanY: pan.y,
      moved: false,
    };
  };

  const handleSvgPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!panDragRef.current.dragging) return;
    const dx = e.clientX - panDragRef.current.startX;
    const dy = e.clientY - panDragRef.current.startY;
    if (Math.hypot(dx, dy) > 4) {
      panDragRef.current.moved = true;
    }
    const svg = svgRef.current;
    const scaleX = svg && svg.clientWidth > 0 ? VIEW_W / svg.clientWidth : 1;
    const scaleY = svg && svg.clientHeight > 0 ? VIEW_H / svg.clientHeight : 1;
    setPan({
      x: panDragRef.current.origPanX + dx * scaleX,
      y: panDragRef.current.origPanY + dy * scaleY,
    });
  };

  const handleSvgPointerUp = () => {
    if (!panDragRef.current.dragging) return;
    const wasClick = !panDragRef.current.moved;
    panDragRef.current.dragging = false;
    if (wasClick) {
      setSelected(null);
      setSelectedRelationKey(null);
    }
  };

  const handleCreateEntity = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId || !title.trim() || !description.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      let endpoint = '/api/knowledge/decisions';
      let payload: Record<string, unknown> = {
        projectId,
        title,
        rationale: description,
      };
      if (entityKind === 'problem') {
        endpoint = '/api/knowledge/problems';
        payload = { projectId, title, description, severity };
      } else if (entityKind === 'solution') {
        endpoint = '/api/knowledge/solutions';
        payload = {
          projectId,
          problemId: problemId === 'NONE' ? null : problemId,
          title,
          description,
        };
      }

      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to save knowledge entity.');
      setTitle('');
      setDescription('');
      setCreateOpen(false);
      await loadGraph();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Save failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleVerifySolution = async (solutionId: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch('/api/knowledge/solutions', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: solutionId, verified: true }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to verify solution.');
      await loadGraph();
      setSelected((prev) => (prev ? { ...prev, meta: 'Verified' } : null));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Verify failed.');
    }
  };

  const isSolutionVerified =
    selected?.type === 'solution' &&
    (selected.meta === 'Verified' || Boolean(matchedDetails?.solution?.verified));

  const quickFocusAnchors = useMemo(
    () => [
      ...nodes.filter((n) => n.type === 'project').slice(0, 3),
      ...nodes.filter((n) => n.type === 'decision' || n.type === 'document').slice(0, 4),
    ],
    [nodes]
  );

  return (
    <div className="w-full space-y-5">
      <PageHeader
        className="mb-0"
        title="Knowledge Graph & Entities"
        description="Verified entity and dependency map built from PostgreSQL projects, documents, decisions, problems, solutions, people, and events."
        actions={
          <Dialog open={createOpen} onOpenChange={setCreateOpen}>
            <DialogTrigger asChild>
              <Button size="sm" disabled={projects.length === 0}>
                <Plus className="mr-2 h-4 w-4" /> Add Decision / Problem / Solution
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader>
                <DialogTitle>Record structured knowledge entity</DialogTitle>
                <DialogDescription>
                  Creates the knowledge entity, links it into the Knowledge Graph, and routes it through the submission workflow.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleCreateEntity} className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1.5">
                    <Label>Entity type</Label>
                    <Select
                      value={entityKind}
                      onValueChange={(v) =>
                        setEntityKind(v as 'decision' | 'problem' | 'solution')
                      }
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="decision">Decision</SelectItem>
                        <SelectItem value="problem">Problem</SelectItem>
                        <SelectItem value="solution">Solution</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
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
                </div>

                {entityKind === 'problem' && (
                  <div className="space-y-1.5">
                    <Label>Severity</Label>
                    <Select
                      value={severity}
                      onValueChange={(v) =>
                        setSeverity(v as 'low' | 'medium' | 'high' | 'critical')
                      }
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="low">Low</SelectItem>
                        <SelectItem value="medium">Medium</SelectItem>
                        <SelectItem value="high">High</SelectItem>
                        <SelectItem value="critical">Critical</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                )}

                {entityKind === 'solution' && (
                  <div className="space-y-1.5">
                    <Label>Solves problem (optional)</Label>
                    <Select value={problemId} onValueChange={setProblemId}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="NONE">Standalone solution</SelectItem>
                        {problems
                          .filter((pr) => pr.project_id === projectId)
                          .map((pr) => (
                            <SelectItem key={pr.id} value={pr.id}>
                              {pr.title}
                            </SelectItem>
                          ))}
                      </SelectContent>
                    </Select>
                  </div>
                )}

                <div className="space-y-1.5">
                  <Label>Title</Label>
                  <Input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Concise entity title"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>
                    {entityKind === 'decision' ? 'Decision rationale' : 'Description'}
                  </Label>
                  <Textarea
                    rows={4}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Minimum 10 characters…"
                    required
                  />
                </div>
                <Button type="submit" className="w-full" disabled={saving}>
                  {saving ? 'Saving…' : `Save ${entityKind}`}
                </Button>
              </form>
            </DialogContent>
          </Dialog>
        }
      />

      {errorMsg && (
        <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription className="text-xs">{errorMsg}</AlertDescription>
        </Alert>
      )}

      {/* Compact metric strip grounded in real PostgreSQL graph counts */}
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Graph Entities
            </p>
            <Network className="h-4 w-4 text-[#23D9F5]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : nodes.length}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            {filteredNodes.length} visible in current filter
          </p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Verified Relationships
            </p>
            <GitBranch className="h-4 w-4 text-[#B78AE8]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : links.length}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            {visibleRelations.length} active across visible nodes
          </p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Document Links
            </p>
            <FileText className="h-4 w-4 text-[#38BDF8]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : documentConnectionCount}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            Files linked to projects, decisions &amp; entities
          </p>
        </div>

        <div className="glass-card p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#A8B4D6]">
              Doc-to-Doc Dependencies
            </p>
            <Info className="h-4 w-4 text-[#7885A8]" />
          </div>
          <p className="mt-2 text-2xl font-semibold tabular-nums text-[#F4F3FF]">
            {loading ? '—' : docToDocCount}
          </p>
          <p className="mt-0.5 text-[11px] text-[#7885A8]">
            Cross-document citations not stored in schema
          </p>
        </div>
      </div>

      {/* Unified Filter Bar */}
      <div className="glass-card flex flex-wrap items-center justify-between gap-3 p-3.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setActiveType('all')}
            className={cn(
              'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
              activeType === 'all'
                ? 'border-[rgba(183,138,232,0.5)] bg-[rgba(140,55,182,0.24)] text-[#F4F3FF]'
                : 'border-[rgba(201,200,221,0.18)] bg-[rgba(25,30,65,0.45)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
            )}
          >
            All ({nodes.length})
          </button>
          {ENTITY_ORDER.map((typeKey) => {
            const meta = TYPE_META[typeKey];
            const count = nodes.filter((n) => n.type === typeKey).length;
            const active = activeType === typeKey;
            return (
              <button
                key={typeKey}
                type="button"
                onClick={() => setActiveType(active ? 'all' : typeKey)}
                className={cn(
                  'flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                  active
                    ? 'border-[rgba(183,138,232,0.5)] bg-[rgba(140,55,182,0.24)] text-[#F4F3FF]'
                    : 'border-[rgba(201,200,221,0.18)] bg-[rgba(25,30,65,0.45)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
                )}
              >
                <span className="h-2 w-2 rounded-full" style={{ background: meta.color }} />
                {meta.label}
                <span className="text-[11px] opacity-75">({count})</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#7885A8]" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search entities…"
              aria-label="Search graph entities"
              className="h-8 w-[180px] pl-8 text-xs"
            />
          </div>
          <Select value={projectFilter} onValueChange={setProjectFilter}>
            <SelectTrigger className="h-8 w-[180px] text-xs" aria-label="Filter graph by project">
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
        </div>
      </div>

      {/* Main Workspace: Relationship Map (8 cols) + Inspector & Legend (4 cols) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <SectionCard
          title="Relationship map"
          description="Project-clustered entity dependency graph. Click a node or edge to inspect verified connections."
          className="xl:col-span-8"
          contentClassName="p-0"
          action={
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setShowAllEdgeLabels((v) => !v)}
                className="h-7 px-2.5 text-[11px]"
                title="Toggle relationship labels on all visible edges"
              >
                {showAllEdgeLabels ? (
                  <>
                    <EyeOff className="mr-1 h-3 w-3" /> Minimal labels
                  </>
                ) : (
                  <>
                    <Eye className="mr-1 h-3 w-3" /> All edge labels
                  </>
                )}
              </Button>
              <Button
                type="button"
                size="icon"
                variant="outline"
                onClick={() => handleZoom(-0.2)}
                className="h-7 w-7"
                aria-label="Zoom out"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <span className="min-w-[42px] text-center text-[11px] font-medium tabular-nums text-[#A8B4D6]">
                {Math.round(zoom * 100)}%
              </span>
              <Button
                type="button"
                size="icon"
                variant="outline"
                onClick={() => handleZoom(0.2)}
                className="h-7 w-7"
                aria-label="Zoom in"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={handleFitView}
                className="h-7 px-2.5 text-[11px]"
                aria-label="Fit to view"
              >
                <Maximize2 className="mr-1 h-3 w-3" /> Fit
              </Button>
            </div>
          }
        >
          {loading ? (
            <div className="flex items-center justify-center py-28 text-sm text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-primary" /> Loading relationship map…
            </div>
          ) : nodes.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={Network}
                title="No graph entities yet"
                description="Add a decision, problem, solution, or upload a document to populate the Knowledge Graph."
              />
            </div>
          ) : filteredNodes.length === 0 ? (
            <div className="flex flex-col items-center justify-center px-6 py-20 text-center">
              <Network className="h-7 w-7 text-[#B78AE8]" />
              <p className="mt-3 text-sm font-medium text-[#F4F3FF]">
                No entities match the current filter
              </p>
              <p className="mt-1 text-xs text-[#A8B4D6]">
                Clear the search or reset entity/project filters to view the full map.
              </p>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setActiveType('all');
                  setProjectFilter('ALL');
                  setRelationFilter('ALL');
                  setSearchQuery('');
                }}
                className="mt-4"
              >
                Reset filters
              </Button>
            </div>
          ) : (
            <div>
              {/* Directional / Interaction helper bar */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[rgba(201,200,221,0.10)] bg-[rgba(8,13,32,0.42)] px-4 py-2 text-[11px] text-[#A8B4D6]">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 rounded bg-[#23D9F5]" /> Outgoing
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 rounded bg-[#B78AE8]" /> Incoming
                  </span>
                  <span className="text-[#7885A8]">Drag background to pan · Click node or line</span>
                </div>
                {(selected || selectedRelation || relationFilter !== 'ALL') && (
                  <button
                    type="button"
                    onClick={() => {
                      setSelected(null);
                      setSelectedRelationKey(null);
                      setRelationFilter('ALL');
                    }}
                    className="inline-flex items-center gap-1 text-[#23D9F5] hover:underline"
                  >
                    <X className="h-3 w-3" /> Clear focus
                  </button>
                )}
              </div>

              <div className="relative overflow-hidden bg-[rgba(6,10,26,0.45)]">
                <svg
                  ref={svgRef}
                  viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
                  onPointerDown={handleSvgPointerDown}
                  onPointerMove={handleSvgPointerMove}
                  onPointerUp={handleSvgPointerUp}
                  onPointerLeave={handleSvgPointerUp}
                  className="h-auto min-h-[460px] w-full select-none cursor-grab active:cursor-grabbing"
                  role="img"
                  aria-label="Interactive knowledge graph visualization"
                >
                  <defs>
                    <marker
                      id="kg-arrow-neutral"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="5"
                      markerHeight="5"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 8 5 L 0 9 z" fill="rgba(168, 180, 214, 0.45)" />
                    </marker>
                    <marker
                      id="kg-arrow-outgoing"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 8 5 L 0 9 z" fill="#23D9F5" />
                    </marker>
                    <marker
                      id="kg-arrow-incoming"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 8 5 L 0 9 z" fill="#B78AE8" />
                    </marker>
                  </defs>

                  <rect
                    data-bg="true"
                    x={0}
                    y={0}
                    width={VIEW_W}
                    height={VIEW_H}
                    fill="transparent"
                  />

                  <g
                    transform={`translate(${VIEW_W / 2 + pan.x}, ${VIEW_H / 2 + pan.y}) scale(${zoom}) translate(${-VIEW_W / 2}, ${-VIEW_H / 2})`}
                  >
                    {/* Directed relationship edges */}
                    {visibleRelations.map((rel) => {
                      const a = positions[rel.source.id];
                      const b = positions[rel.target.id];
                      if (!a || !b) return null;

                      const dx = b.x - a.x;
                      const dy = b.y - a.y;
                      const dist = Math.hypot(dx, dy) || 1;
                      const rA = nodeRadius[rel.source.type] + 3;
                      const rB = nodeRadius[rel.target.type] + 5;
                      const startX = a.x + (dx / dist) * rA;
                      const startY = a.y + (dy / dist) * rA;
                      const endX = b.x - (dx / dist) * rB;
                      const endY = b.y - (dy / dist) * rB;

                      const isSelectedEdge = selectedRelationKey === rel.key;
                      const isOutgoing = selected?.id === rel.source.id;
                      const isIncoming = selected?.id === rel.target.id;
                      const isHighlighted = isSelectedEdge || isOutgoing || isIncoming;
                      const dim = Boolean(
                        (selected && !isOutgoing && !isIncoming) ||
                          (selectedRelation && !isSelectedEdge)
                      );

                      const strokeColor = isSelectedEdge
                        ? '#F4F3FF'
                        : isOutgoing
                          ? '#23D9F5'
                          : isIncoming
                            ? '#B78AE8'
                            : 'rgba(168, 180, 214, 0.30)';

                      const markerEnd = isSelectedEdge || isOutgoing
                        ? 'url(#kg-arrow-outgoing)'
                        : isIncoming
                          ? 'url(#kg-arrow-incoming)'
                          : 'url(#kg-arrow-neutral)';

                      const showEdgeText =
                        isHighlighted || showAllEdgeLabels || (zoom >= 1.35 && !dim);

                      const midX = (startX + endX) / 2;
                      const midY = (startY + endY) / 2;

                      return (
                        <g
                          key={rel.key}
                          onClick={(ev) => {
                            ev.stopPropagation();
                            setSelected(null);
                            setSelectedRelationKey(isSelectedEdge ? null : rel.key);
                          }}
                          className="cursor-pointer"
                          opacity={dim ? 0.16 : 1}
                        >
                          {/* Wide invisible hit target for easy edge inspection */}
                          <line
                            x1={startX}
                            y1={startY}
                            x2={endX}
                            y2={endY}
                            stroke="transparent"
                            strokeWidth={14}
                          />
                          <line
                            x1={startX}
                            y1={startY}
                            x2={endX}
                            y2={endY}
                            stroke={strokeColor}
                            strokeWidth={isHighlighted ? 2.2 : 1.3}
                            markerEnd={markerEnd}
                          />
                          {showEdgeText && (
                            <g transform={`translate(${midX}, ${midY})`}>
                              <rect
                                x={-Math.min(72, rel.relationLabel.length * 3.1 + 10)}
                                y={-9}
                                width={Math.min(144, rel.relationLabel.length * 6.2 + 20)}
                                height={16}
                                rx={5}
                                fill="rgba(8, 13, 32, 0.88)"
                                stroke={
                                  isHighlighted
                                    ? 'rgba(183, 138, 232, 0.45)'
                                    : 'rgba(201, 200, 221, 0.18)'
                                }
                                strokeWidth={0.8}
                              />
                              <text
                                textAnchor="middle"
                                dy="0.28em"
                                fontSize={9.5}
                                fontWeight={isHighlighted ? 600 : 400}
                                fill={isHighlighted ? '#F4F3FF' : '#A8B4D6'}
                              >
                                {rel.relationLabel}
                              </text>
                            </g>
                          )}
                        </g>
                      );
                    })}

                    {/* Entity nodes */}
                    {filteredNodes.map((n) => {
                      const p = positions[n.id];
                      if (!p) return null;
                      const r = nodeRadius[n.type];
                      const isSelected = selected?.id === n.id;
                      const isRelEndpoint =
                        selectedRelation &&
                        (selectedRelation.source.id === n.id ||
                          selectedRelation.target.id === n.id);
                      const isNeighbor = Boolean(selectedNeighborIds?.has(n.id));
                      const dim = Boolean(
                        (selected && !isSelected && !isNeighbor) ||
                          (selectedRelation && !isRelEndpoint)
                      );

                      const shortLabel = truncateLabel(n.label, n.type === 'project' ? 24 : 20);
                      const pillWidth = Math.min(168, Math.max(66, shortLabel.length * 6.3 + 16));
                      const typeBadge =
                        n.type === 'project'
                          ? 'PRJ'
                          : n.type === 'document'
                            ? 'DOC'
                            : n.type === 'decision'
                              ? 'DEC'
                              : n.type === 'problem'
                                ? 'PRB'
                                : n.type === 'solution'
                                  ? 'SOL'
                                  : n.type === 'employee'
                                    ? 'PPL'
                                    : 'EVT';

                      return (
                        <g
                          key={n.id}
                          transform={`translate(${p.x},${p.y})`}
                          onClick={(ev) => {
                            ev.stopPropagation();
                            handleSelectNode(n);
                          }}
                          className="cursor-pointer"
                          opacity={dim ? 0.22 : 1}
                        >
                          <title>{`${TYPE_META[n.type].label}: ${n.label}\n${n.detail}`}</title>
                          {(isSelected || isRelEndpoint) && (
                            <circle
                              r={r + 7}
                              fill="none"
                              stroke={nodeTypeColor[n.type]}
                              strokeOpacity={0.65}
                              strokeWidth={2}
                            />
                          )}
                          <circle
                            r={r}
                            fill={
                              isSelected
                                ? 'rgba(30, 34, 78, 0.96)'
                                : 'rgba(13, 20, 44, 0.94)'
                            }
                            stroke={nodeTypeColor[n.type]}
                            strokeWidth={isSelected || n.type === 'project' ? 2.4 : 1.8}
                          />
                          <text
                            textAnchor="middle"
                            dy="0.34em"
                            fontSize={n.type === 'project' ? 10 : 9}
                            fontWeight={700}
                            letterSpacing="0.06em"
                            fill={nodeTypeColor[n.type]}
                          >
                            {typeBadge}
                          </text>

                          {/* Readable pill label below node */}
                          <g transform={`translate(0, ${r + 14})`}>
                            <rect
                              x={-pillWidth / 2}
                              y={-9}
                              width={pillWidth}
                              height={18}
                              rx={6}
                              fill="rgba(8, 13, 32, 0.90)"
                              stroke={
                                isSelected
                                  ? nodeTypeColor[n.type]
                                  : 'rgba(201, 200, 221, 0.18)'
                              }
                              strokeWidth={isSelected ? 1.1 : 0.8}
                            />
                            <text
                              textAnchor="middle"
                              dy="0.32em"
                              fontSize={n.type === 'project' ? 11 : 10}
                              fontWeight={n.type === 'project' || isSelected ? 600 : 400}
                              fill="#F4F3FF"
                            >
                              {shortLabel}
                            </text>
                          </g>
                        </g>
                      );
                    })}
                  </g>
                </svg>
              </div>

              {/* Relationship Type Breakdown Bar */}
              {relationTypeCounts.length > 0 && (
                <div className="border-t border-[rgba(201,200,221,0.12)] px-4 py-3">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
                      Verified relationship types ({normalizedRelations.length})
                    </p>
                    {relationFilter !== 'ALL' && (
                      <button
                        type="button"
                        onClick={() => setRelationFilter('ALL')}
                        className="text-[11px] text-[#23D9F5] hover:underline"
                      >
                        Show all relationships
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {relationTypeCounts.map(([relName, count]) => {
                      const active = relationFilter === relName;
                      return (
                        <button
                          key={relName}
                          type="button"
                          onClick={() => setRelationFilter(active ? 'ALL' : relName)}
                          className={cn(
                            'rounded-md border px-2.5 py-1 text-[11px] transition-colors',
                            active
                              ? 'border-[rgba(35,217,245,0.5)] bg-[rgba(35,217,245,0.14)] text-[#78E8F5]'
                              : 'border-[rgba(201,200,221,0.14)] bg-[rgba(17,26,53,0.5)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.45)] hover:text-[#F4F3FF]'
                          )}
                        >
                          {relName} <span className="opacity-70">({count})</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </SectionCard>

        {/* Right Side Panel: Entity & Relationship Inspector + Compact Legend */}
        <div className="space-y-5 xl:col-span-4">
          <SectionCard
            title={selectedRelation ? 'Relationship details' : 'Entity & dependency inspector'}
            description={
              selectedRelation
                ? 'Verified link stored in PostgreSQL.'
                : selected
                  ? 'Metadata and incoming/outgoing links.'
                  : 'Select any entity node or connecting line.'
            }
          >
            {selectedRelation ? (
              <div className="space-y-4">
                <div className="glass-subtle rounded-xl p-3.5 space-y-3">
                  <div>
                    <p className="text-[10px] font-medium uppercase tracking-wider text-[#7885A8]">
                      Source entity
                    </p>
                    <button
                      type="button"
                      onClick={() => handleSelectNode(selectedRelation.source)}
                      className="mt-1 flex items-center gap-2 text-left text-sm font-medium text-[#F4F3FF] hover:text-[#23D9F5]"
                    >
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ background: nodeTypeColor[selectedRelation.source.type] }}
                      />
                      {selectedRelation.source.label}
                    </button>
                  </div>

                  <div className="flex items-center gap-2 pl-1">
                    <ArrowRight className="h-3.5 w-3.5 text-[#23D9F5]" />
                    <Badge
                      variant="outline"
                      className="border-[rgba(35,217,245,0.4)] bg-[rgba(35,217,245,0.10)] text-[11px] text-[#78E8F5]"
                    >
                      {selectedRelation.relationLabel}
                    </Badge>
                  </div>

                  <div>
                    <p className="text-[10px] font-medium uppercase tracking-wider text-[#7885A8]">
                      Target entity
                    </p>
                    <button
                      type="button"
                      onClick={() => handleSelectNode(selectedRelation.target)}
                      className="mt-1 flex items-center gap-2 text-left text-sm font-medium text-[#F4F3FF] hover:text-[#23D9F5]"
                    >
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ background: nodeTypeColor[selectedRelation.target.type] }}
                      />
                      {selectedRelation.target.label}
                    </button>
                  </div>
                </div>

                <div className="rounded-xl border border-[rgba(183,138,232,0.28)] bg-[rgba(140,55,182,0.10)] p-3.5">
                  <p className="text-[11px] font-medium uppercase tracking-wider text-[#B78AE8]">
                    Why this connection exists
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-[#F4F3FF]">
                    {selectedRelation.explanation}
                  </p>
                  {selectedRelation.rawLink.label && (
                    <p className="mt-2 font-mono text-[10px] text-[#7885A8]">
                      Relation key: {selectedRelation.rawLink.label}
                    </p>
                  )}
                </div>
              </div>
            ) : selected ? (
              <div className="space-y-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                      style={{
                        color: nodeTypeColor[selected.type],
                        borderColor: `${nodeTypeColor[selected.type]}66`,
                        background: `${nodeTypeColor[selected.type]}16`,
                      }}
                    >
                      {TYPE_META[selected.type].label}
                      {selected.meta &&
                      selected.meta.toLowerCase() !== TYPE_META[selected.type].label.toLowerCase()
                        ? ` · ${selected.meta}`
                        : ''}
                    </span>

                    {matchedDetails?.projectLabel && (
                      <Badge
                        variant="secondary"
                        className="border border-[rgba(201,200,221,0.14)] text-[11px] text-[#A8B4D6]"
                      >
                        {matchedDetails.projectLabel}
                      </Badge>
                    )}

                    {selected.type === 'solution' && (
                      <Badge
                        variant="outline"
                        className={cn(
                          'text-[10px]',
                          isSolutionVerified
                            ? 'border-success/40 bg-success/10 text-success'
                            : 'border-warning/40 bg-warning/10 text-warning'
                        )}
                      >
                        {isSolutionVerified ? 'Verified' : 'Unverified'}
                      </Badge>
                    )}
                  </div>

                  <h3 className="mt-3 text-base font-semibold leading-snug text-[#F4F3FF]">
                    {selected.label}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#A8B4D6] sm:text-sm">
                    {matchedDetails?.doc?.summary || selected.detail}
                  </p>

                  {/* Authentic enriched metadata when matched */}
                  {(matchedDetails?.doc ||
                    matchedDetails?.decision ||
                    matchedDetails?.problem) && (
                    <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-[#A8B4D6]">
                      {matchedDetails.doc?.category && (
                        <span className="glass-subtle rounded-md px-2 py-0.5">
                          Category: {matchedDetails.doc.category}
                        </span>
                      )}
                      {matchedDetails.doc?.processing_status && (
                        <span className="glass-subtle rounded-md px-2 py-0.5">
                          Status: {matchedDetails.doc.processing_status}
                        </span>
                      )}
                      {typeof matchedDetails.doc?.knowledge_record_count === 'number' && (
                        <span className="glass-subtle rounded-md px-2 py-0.5">
                          {matchedDetails.doc.knowledge_record_count} extracted records
                        </span>
                      )}
                      {matchedDetails.decision?.status && (
                        <span className="glass-subtle rounded-md px-2 py-0.5">
                          Decision status: {matchedDetails.decision.status}
                        </span>
                      )}
                      {matchedDetails.problem?.severity && (
                        <span className="glass-subtle rounded-md px-2 py-0.5">
                          Severity: {matchedDetails.problem.severity}
                        </span>
                      )}
                    </div>
                  )}

                  {selected.type === 'solution' &&
                    !isSolutionVerified &&
                    (user?.role === 'ADMIN' || user?.role === 'MANAGER') && (
                      <Button
                        size="sm"
                        variant="secondary"
                        className="mt-4"
                        onClick={() => handleVerifySolution(selected.id)}
                      >
                        <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" /> Verify solution
                      </Button>
                    )}
                </div>

                {/* Outgoing connections */}
                <div className="border-t border-[rgba(201,200,221,0.12)] pt-3">
                  <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-[#23D9F5]">
                    <ArrowUpRight className="h-3.5 w-3.5" /> Outgoing links ({selectedOutgoing.length})
                  </p>
                  {selectedOutgoing.length === 0 ? (
                    <p className="mt-1.5 text-xs text-[#7885A8]">No outgoing links recorded.</p>
                  ) : (
                    <ul className="mt-2 space-y-1.5">
                      {selectedOutgoing.map((r) => (
                        <li key={r.key}>
                          <div className="glass-subtle flex items-center justify-between gap-2 rounded-lg px-2.5 py-2">
                            <button
                              type="button"
                              onClick={() => handleSelectNode(r.target)}
                              className="flex min-w-0 flex-1 items-center gap-2 text-left text-xs text-[#F4F3FF] hover:text-[#23D9F5]"
                            >
                              <span
                                className="h-2 w-2 shrink-0 rounded-full"
                                style={{ background: nodeTypeColor[r.target.type] }}
                              />
                              <span className="truncate font-medium">{r.target.label}</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setSelectedRelationKey(r.key)}
                              className="shrink-0 rounded border border-[rgba(35,217,245,0.28)] bg-[rgba(35,217,245,0.08)] px-1.5 py-0.5 text-[10px] text-[#78E8F5] hover:border-[rgba(35,217,245,0.55)]"
                            >
                              {r.relationLabel}
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {/* Incoming connections */}
                <div className="border-t border-[rgba(201,200,221,0.12)] pt-3">
                  <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-[#B78AE8]">
                    <ArrowDownLeft className="h-3.5 w-3.5" /> Incoming links ({selectedIncoming.length})
                  </p>
                  {selectedIncoming.length === 0 ? (
                    <p className="mt-1.5 text-xs text-[#7885A8]">No incoming links recorded.</p>
                  ) : (
                    <ul className="mt-2 space-y-1.5">
                      {selectedIncoming.map((r) => (
                        <li key={r.key}>
                          <div className="glass-subtle flex items-center justify-between gap-2 rounded-lg px-2.5 py-2">
                            <button
                              type="button"
                              onClick={() => handleSelectNode(r.source)}
                              className="flex min-w-0 flex-1 items-center gap-2 text-left text-xs text-[#F4F3FF] hover:text-[#B78AE8]"
                            >
                              <span
                                className="h-2 w-2 shrink-0 rounded-full"
                                style={{ background: nodeTypeColor[r.source.type] }}
                              />
                              <span className="truncate font-medium">{r.source.label}</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setSelectedRelationKey(r.key)}
                              className="shrink-0 rounded border border-[rgba(183,138,232,0.3)] bg-[rgba(140,55,182,0.14)] px-1.5 py-0.5 text-[10px] text-[#D6BAFF] hover:border-[rgba(183,138,232,0.6)]"
                            >
                              {r.relationLabel}
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-start gap-2.5 rounded-xl border border-[rgba(201,200,221,0.14)] bg-[rgba(12,18,41,0.5)] p-3">
                  <Compass className="mt-0.5 h-4 w-4 shrink-0 text-[#23D9F5]" />
                  <p className="text-xs leading-relaxed text-[#A8B4D6]">
                    Click any node to highlight its direct incoming &amp; outgoing dependencies, or click a connecting edge to inspect why that link exists.
                  </p>
                </div>

                {quickFocusAnchors.length > 0 && (
                  <div>
                    <p className="text-[11px] font-medium uppercase tracking-wider text-[#7885A8]">
                      Quick jump to entities
                    </p>
                    <ul className="mt-2 space-y-1.5">
                      {quickFocusAnchors.map((n) => (
                        <li key={n.id}>
                          <button
                            type="button"
                            onClick={() => handleSelectNode(n)}
                            className="glass-subtle flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs text-[#F4F3FF] transition-colors hover:border-[rgba(166,77,219,0.5)]"
                          >
                            <span className="flex min-w-0 items-center gap-2">
                              <span
                                className="h-2 w-2 shrink-0 rounded-full"
                                style={{ background: nodeTypeColor[n.type] }}
                              />
                              <span className="truncate font-medium">{n.label}</span>
                            </span>
                            <span className="shrink-0 text-[10px] text-[#7885A8]">
                              {TYPE_META[n.type].label}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="rounded-xl border border-[rgba(201,200,221,0.12)] bg-[rgba(8,13,32,0.45)] p-3">
                  <p className="text-[11px] font-medium text-[#F4F3FF]">
                    Data provenance note
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#7885A8]">
                    Every connection rendered here comes from verified PostgreSQL records in{' '}
                    <code className="text-[#A8B4D6]">knowledge_relations</code>. Document-to-project, document-to-decision, decision, problem-to-solution, person, and technology links are live; explicit document-to-document citation links are not yet tracked in the schema.
                  </p>
                </div>
              </div>
            )}
          </SectionCard>

          <SectionCard title="Entity & edge legend" description="Entity types and link direction.">
            <div className="grid grid-cols-2 gap-2">
              {ENTITY_ORDER.map((typeKey) => {
                const meta = TYPE_META[typeKey];
                const Icon = meta.icon;
                const count = nodes.filter((n) => n.type === typeKey).length;
                return (
                  <button
                    key={typeKey}
                    type="button"
                    onClick={() => setActiveType(activeType === typeKey ? 'all' : typeKey)}
                    className="glass-subtle flex items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs text-[#A8B4D6] hover:text-[#F4F3FF]"
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" style={{ color: meta.color }} />
                    <span className="truncate">{meta.label}</span>
                    <span className="ml-auto text-[11px] tabular-nums text-[#7885A8]">{count}</span>
                  </button>
                );
              })}
            </div>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
