'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  BadgeCheck,
  Bot,
  FileText,
  Info,
  Loader2,
  MessageSquarePlus,
  Mic,
  MicOff,
  Send,
  Sparkles,
  Square,
  Trash2,
  User,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { PageHeader } from '@/components/layout/page-header';
import { SectionCard } from '@/components/layout/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useAuth } from '@/components/providers/auth-provider';
import { cn } from '@/lib/utils';

interface CitationItem {
  chunkId: string;
  documentId?: string | null;
  reportId?: string | null;
  projectName: string;
  documentTitle: string;
  originalFilename?: string | null;
  pageNumber?: number | null;
  sectionRef?: string | null;
  excerpt: string;
  score: number;
}

interface AssistantMessageRow {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations?: CitationItem[];
  follow_ups?: string[];
  documented_facts?: string[];
  ai_interpretation?: string | null;
  missing_evidence?: string | null;
  created_at?: string;
}

interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

interface ProjectOption {
  id: string;
  name: string;
}

interface BrowserSpeechRecognitionAlternative {
  transcript: string;
}

interface BrowserSpeechRecognitionResult {
  isFinal: boolean;
  0: BrowserSpeechRecognitionAlternative;
}

interface BrowserSpeechRecognitionEvent extends Event {
  resultIndex: number;
  results: ArrayLike<BrowserSpeechRecognitionResult>;
}

interface BrowserSpeechRecognitionErrorEvent extends Event {
  error: string;
}

interface BrowserSpeechRecognition extends EventTarget {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onerror: ((event: BrowserSpeechRecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

function toSpokenEnglishText(markdown: string): string {
  return markdown
    .replace(/\[(\d+)\]/g, '')
    .replace(/```[\s\S]*?```/g, ' Code snippet omitted. ')
    .replace(/[`*_#>]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const DEFAULT_SUGGESTIONS = [
  'What key architectural decisions have been recorded recently?',
  'What root causes and solutions were documented for pipeline or sync failures?',
  'Which technical risks or open problems still need resolution?',
];

export default function AssistantPage() {
  const { user } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AssistantMessageRow[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [projectScope, setProjectScope] = useState<string>('ALL');
  const [input, setInput] = useState('');
  const [thinking, setThinking] = useState(false);
  const [loadingConv, setLoadingConv] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState(true);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const finalTranscriptRef = useRef('');
  const askRef = useRef<(q: string, fromVoice?: boolean) => void>(() => {});

  const stopSpeaking = useCallback(() => {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMessageId(null);
  }, []);

  const speakEnglishText = useCallback(
    (text: string, messageId: string) => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
      const clean = toSpokenEnglishText(text);
      if (!clean) return;
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.lang = 'en-US';
      utterance.rate = 1.0;
      const voices = window.speechSynthesis.getVoices();
      const englishVoice =
        voices.find((v) => v.lang.toLowerCase().startsWith('en-us')) ||
        voices.find((v) => v.lang.toLowerCase().startsWith('en'));
      if (englishVoice) utterance.voice = englishVoice;
      utterance.onend = () => setSpeakingMessageId((curr) => (curr === messageId ? null : curr));
      utterance.onerror = () => setSpeakingMessageId((curr) => (curr === messageId ? null : curr));
      setSpeakingMessageId(messageId);
      window.speechSynthesis.speak(utterance);
    },
    []
  );

  const loadSidebar = useCallback(async () => {
    try {
      const [convRes, projRes] = await Promise.all([
        fetch('/api/assistant/conversations', { cache: 'no-store' }),
        fetch('/api/projects', { cache: 'no-store' }),
      ]);
      if (convRes.ok) {
        const cData = await convRes.json();
        setConversations(cData.conversations ?? []);
      }
      if (projRes.ok) {
        const pData = await projRes.json();
        setProjects(pData.projects ?? []);
      }
    } catch {
      // ignore initial sidebar fetch error
    }
  }, []);

  useEffect(() => {
    if (user) loadSidebar();
  }, [user, loadSidebar]);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'end',
    });
  }, [messages, thinking]);

  const openConversation = async (id: string) => {
    setLoadingConv(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/assistant/conversations/${id}`, {
        cache: 'no-store',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to load conversation.');
      setActiveConversationId(id);
      setMessages(data.messages ?? []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to load conversation.');
    } finally {
      setLoadingConv(false);
    }
  };

  const deleteConversation = async (id: string) => {
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/assistant/conversations/${id}`, {
        method: 'DELETE',
      });
      if (!res.ok) throw new Error('Failed to delete conversation.');
      if (activeConversationId === id) {
        setActiveConversationId(null);
        setMessages([]);
      }
      await loadSidebar();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
      stopSpeaking();
    };
  }, [stopSpeaking]);

  const ask = useCallback(async (question: string, fromVoice = false) => {
    const q = question.trim();
    if (!q || thinking) return;

    setErrorMsg(null);
    setInput('');
    const tempUserMsg: AssistantMessageRow = {
      id: `temp-u-${Date.now()}`,
      role: 'user',
      content: q,
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setThinking(true);

    try {
      const res = await fetch('/api/assistant/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: q,
          conversationId: activeConversationId,
          projectId: projectScope === 'ALL' ? null : projectScope,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || 'Assistant query failed.');
      }

      if (data.conversationId && data.conversationId !== activeConversationId) {
        setActiveConversationId(data.conversationId);
      }
      setMessages((prev) => [...prev, data.message]);
      if ((fromVoice || voiceReplyEnabled) && data.message?.content) {
        speakEnglishText(data.message.content, data.message.id || `voice-${Date.now()}`);
      }
      await loadSidebar();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : 'Unable to reach AI Knowledge Assistant.'
      );
    } finally {
      setThinking(false);
    }
  }, [activeConversationId, loadSidebar, projectScope, speakEnglishText, thinking, voiceReplyEnabled]);

  useEffect(() => {
    askRef.current = ask;
  }, [ask]);

  const toggleListening = () => {
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    stopSpeaking();
    setErrorMsg(null);
    const win = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const SpeechRecognitionCtor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechRecognitionCtor) {
      setErrorMsg('English voice conversation requires Google Chrome or Microsoft Edge microphone support.');
      return;
    }

    try {
      const recognition = new SpeechRecognitionCtor();
      recognition.lang = 'en-US';
      recognition.interimResults = true;
      recognition.continuous = false;
      finalTranscriptRef.current = '';

      recognition.onresult = (event) => {
        let combined = '';
        let finals = '';
        for (let i = 0; i < event.results.length; i += 1) {
          const chunk = event.results[i][0]?.transcript || '';
          combined += chunk;
          if (event.results[i].isFinal) finals += chunk;
        }
        setInput(combined.trim());
        if (finals.trim()) finalTranscriptRef.current = finals.trim();
      };

      recognition.onerror = (event) => {
        setListening(false);
        if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
          setErrorMsg('Microphone permission was denied. Allow microphone access in browser site settings.');
        } else if (event.error !== 'no-speech' && event.error !== 'aborted') {
          setErrorMsg(`Voice recognition error: ${event.error}`);
        }
      };

      recognition.onend = () => {
        setListening(false);
        const spoken = finalTranscriptRef.current.trim();
        finalTranscriptRef.current = '';
        if (spoken) {
          askRef.current(spoken, true);
        }
      };

      recognitionRef.current = recognition;
      recognition.start();
      setListening(true);
    } catch {
      setListening(false);
      setErrorMsg('Unable to start English voice recognition.');
    }
  };

  return (
    <div className="flex h-[calc(100vh-6.25rem)] w-full flex-col">
      <PageHeader
        className="mb-4"
        title="AI Knowledge Assistant"
        description="Ask natural-language questions across authorized documents, transcripts, reports, decisions, and solutions."
        actions={
          <div className="flex items-center gap-2">
            <Select value={projectScope} onValueChange={setProjectScope}>
              <SelectTrigger className="w-[190px]">
                <SelectValue placeholder="Project scope" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All authorized projects</SelectItem>
                {projects.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                stopSpeaking();
                setActiveConversationId(null);
                setMessages([]);
                setErrorMsg(null);
              }}
            >
              <MessageSquarePlus className="mr-1.5 h-4 w-4" /> New chat
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <Alert variant="destructive" className="mb-4 border-destructive/50 bg-destructive/10">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription className="text-xs">{errorMsg}</AlertDescription>
        </Alert>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-5 lg:grid-cols-4">
        {/* Conversation history */}
        <div className="hidden min-h-0 lg:flex lg:flex-col">
          <SectionCard
            title="Conversation history"
            description="Persisted per user."
            className="flex min-h-0 flex-1 flex-col"
            contentClassName="min-h-0 flex-1 overflow-y-auto scrollbar-slim p-3"
          >
            {conversations.length === 0 ? (
              <p className="px-2 py-4 text-xs text-muted-foreground">
                No past conversations yet. Ask a question to begin.
              </p>
            ) : (
              <ul className="space-y-1">
                {conversations.map((c) => (
                  <li key={c.id} className="group flex items-center gap-1">
                    <button
                      className={cn(
                        'min-w-0 flex-1 rounded-lg px-3 py-2 text-left text-sm transition-colors',
                        activeConversationId === c.id
                          ? 'bg-secondary text-foreground'
                          : 'text-muted-foreground hover:bg-secondary/60 hover:text-foreground'
                      )}
                      onClick={() => openConversation(c.id)}
                    >
                      <span className="block truncate">{c.title}</span>
                      <span className="text-[11px] text-muted-foreground/70">
                        {new Date(c.updated_at).toLocaleDateString()}
                      </span>
                    </button>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="h-7 w-7 opacity-0 transition-opacity group-hover:opacity-100 text-muted-foreground hover:text-destructive"
                      onClick={() => deleteConversation(c.id)}
                      aria-label="Delete conversation"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
        </div>

        {/* Chat column */}
        <div className="glass-card flex min-h-0 flex-col lg:col-span-3">
          <div className="flex items-center justify-between border-b border-[rgba(201,200,221,0.14)] px-5 py-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[rgba(183,138,232,0.28)] bg-[rgba(140,55,182,0.18)]">
                <Bot className="h-4 w-4 text-primary" />
              </div>
              <div>
                <p className="text-sm font-medium">Knowledge Assistant</p>
                <p className="text-[11px] text-muted-foreground">
                  Gemini RAG + pgvector hybrid retrieval · RBAC-scoped
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant={voiceReplyEnabled ? 'secondary' : 'ghost'}
                size="sm"
                onClick={() => {
                  if (speakingMessageId) stopSpeaking();
                  setVoiceReplyEnabled((v) => !v);
                }}
                title="Toggle English voice responses"
              >
                {voiceReplyEnabled ? (
                  <Volume2 className="mr-1.5 h-3.5 w-3.5 text-accent" />
                ) : (
                  <VolumeX className="mr-1.5 h-3.5 w-3.5 text-muted-foreground" />
                )}
                <span className="hidden sm:inline">
                  {voiceReplyEnabled ? 'Voice On' : 'Voice Off'}
                </span>
              </Button>
              {conversations.length > 0 && (
                <div className="lg:hidden">
                  <Select
                    value={activeConversationId || ''}
                    onValueChange={(id) => {
                      if (id) openConversation(id);
                    }}
                  >
                    <SelectTrigger className="h-8 w-[140px] text-xs">
                      <SelectValue placeholder="History" />
                    </SelectTrigger>
                    <SelectContent>
                      {conversations.map((c) => (
                        <SelectItem key={c.id} value={c.id}>
                          {c.title}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              )}
              {activeConversationId && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteConversation(activeConversationId)}
                  aria-label="Delete active conversation"
                >
                  <Trash2 className="mr-2 h-3.5 w-3.5" /> Delete thread
                </Button>
              )}
            </div>
          </div>

          <ScrollArea className="min-h-0 flex-1">
            <div
              className="space-y-5 px-5 py-5 scrollbar-slim"
              style={{ maxHeight: 'calc(100vh - 21rem)' }}
            >
              {loadingConv ? (
                <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin text-primary" /> Loading conversation…
                </div>
              ) : messages.length === 0 ? (
                <div className="flex gap-3">
                  <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[rgba(183,138,232,0.3)] bg-[rgba(140,55,182,0.20)]">
                    <Bot className="h-3.5 w-3.5 text-primary" />
                  </div>
                  <div className="glass-purple min-w-0 flex-1 rounded-2xl rounded-tl-sm p-4">
                    <p className="text-sm leading-relaxed text-foreground">
                      Ask about organizational decisions, technical discussions, past incidents, or uploaded reports. Answers are grounded strictly in retrieved evidence from your authorized projects, with page/section citations and explicit missing-evidence notices.
                    </p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      {DEFAULT_SUGGESTIONS.map((s) => (
                        <button
                          key={s}
                          onClick={() => ask(s)}
                          className="glass-subtle rounded-full px-3 py-1 text-xs text-[#A8B4D6] transition-colors hover:border-[rgba(35,217,245,0.45)] hover:text-[#23D9F5]"
                        >
                          {s}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                messages.map((m) =>
                  m.role === 'user' ? (
                    <div key={m.id} className="flex justify-end gap-3">
                      <div className="max-w-[75%] rounded-2xl rounded-tr-sm border border-[rgba(183,138,232,0.38)] bg-[linear-gradient(135deg,rgba(140,55,182,0.28),rgba(98,59,190,0.22))] px-4 py-2.5 shadow-[0_6px_20px_rgba(98,59,190,0.22)]">
                        <p className="text-sm leading-relaxed">{m.content}</p>
                      </div>
                      <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-secondary">
                        <User className="h-3.5 w-3.5 text-muted-foreground" />
                      </div>
                    </div>
                  ) : (
                    <AnswerCard
                      key={m.id}
                      message={m}
                      onAsk={ask}
                      isSpeaking={speakingMessageId === m.id}
                      onToggleSpeak={() =>
                        speakingMessageId === m.id
                          ? stopSpeaking()
                          : speakEnglishText(m.content, m.id)
                      }
                    />
                  )
                )
              )}

              {thinking && (
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Sparkles className="h-3.5 w-3.5 animate-pulse text-primary" />
                  Retrieving semantic + keyword evidence and synthesizing grounded response…
                </div>
              )}
              <div ref={scrollRef} />
            </div>
          </ScrollArea>

          <div className="border-t border-[rgba(201,200,221,0.14)] p-4">
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                ask(input);
              }}
            >
              <Input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  listening
                    ? 'Listening in English… speak your question clearly'
                    : 'Ask across authorized documents, transcripts, and decisions…'
                }
                aria-label="Ask the knowledge assistant"
              />
              <Button
                type="button"
                size="icon"
                variant={listening ? 'destructive' : 'outline'}
                onClick={toggleListening}
                disabled={thinking}
                aria-label={listening ? 'Stop English voice input' : 'Start English voice input'}
                title={listening ? 'Stop listening' : 'Speak in English'}
              >
                {listening ? (
                  <MicOff className="h-4 w-4 animate-pulse" />
                ) : (
                  <Mic className="h-4 w-4 text-primary" />
                )}
              </Button>
              <Button
                type="submit"
                size="icon"
                disabled={!input.trim() || thinking}
                aria-label="Send question"
              >
                <Send className="h-4 w-4" />
              </Button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}

function AnswerCard({
  message,
  onAsk,
  isSpeaking,
  onToggleSpeak,
}: {
  message: AssistantMessageRow;
  onAsk: (q: string) => void;
  isSpeaking: boolean;
  onToggleSpeak: () => void;
}) {
  const citations = message.citations ?? [];
  const facts = message.documented_facts ?? [];
  const followUps = message.follow_ups ?? [];

  return (
    <div className="flex gap-3">
      <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[rgba(183,138,232,0.3)] bg-[rgba(140,55,182,0.20)]">
        <Bot className="h-3.5 w-3.5 text-primary" />
      </div>
      <div className="glass-purple min-w-0 flex-1 space-y-3 rounded-2xl rounded-tl-sm p-4">
        <div className="flex items-start justify-between gap-2">
          <p className="text-sm leading-relaxed text-foreground whitespace-pre-wrap">
            {message.content}
          </p>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0 text-muted-foreground hover:text-accent"
            onClick={onToggleSpeak}
            aria-label={isSpeaking ? 'Stop reading aloud' : 'Read answer aloud in English'}
            title={isSpeaking ? 'Stop reading' : 'Listen in English'}
          >
            {isSpeaking ? <Square className="h-3.5 w-3.5 text-accent" /> : <Volume2 className="h-3.5 w-3.5" />}
          </Button>
        </div>

        {facts.length > 0 && (
          <div className="glass-subtle rounded-xl p-3">
            <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-success">
              Documented facts
            </p>
            <ul className="list-disc space-y-1 pl-4 text-xs text-foreground/90">
              {facts.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          </div>
        )}

        {message.ai_interpretation && (
          <div className="rounded-xl border border-[rgba(35,217,245,0.28)] bg-[rgba(35,217,245,0.06)] p-3">
            <p className="text-[11px] font-medium uppercase tracking-wider text-accent">
              AI interpretation
            </p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              {message.ai_interpretation}
            </p>
          </div>
        )}

        {message.missing_evidence && (
          <p className="flex items-start gap-1.5 rounded-lg border border-warning/30 bg-warning/10 p-3 text-xs leading-relaxed text-warning">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              <strong>Missing evidence:</strong> {message.missing_evidence}
            </span>
          </p>
        )}

        {citations.length > 0 && (
          <div className="glass-subtle rounded-xl p-3">
            <p className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              <BadgeCheck className="h-3.5 w-3.5 text-success" /> Verified sources ({citations.length})
            </p>
            <ul className="space-y-2.5">
              {citations.map((c) => (
                <li
                  key={c.chunkId}
                  className="rounded-lg border border-[rgba(201,200,221,0.14)] bg-[rgba(8,13,32,0.45)] p-2.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {c.documentId ? (
                      <button
                        type="button"
                        onClick={() => {
                          fetch(`/api/documents/${c.documentId}/download`, { cache: 'no-store' })
                            .then((r) => (r.ok ? r.json() : null))
                            .then((d) => {
                              if (d?.url) window.open(d.url, '_blank', 'noopener,noreferrer');
                            })
                            .catch(() => {});
                        }}
                        className="flex items-center gap-1.5 font-medium text-accent hover:text-[#78E8F5] hover:underline text-left"
                      >
                        <FileText className="h-3.5 w-3.5 text-accent shrink-0" />
                        {c.documentTitle}
                      </button>
                    ) : (
                      <span className="flex items-center gap-1.5 font-medium text-foreground">
                        <FileText className="h-3.5 w-3.5 text-accent shrink-0" />
                        {c.documentTitle}
                      </span>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="secondary" className="text-[10px]">
                        {c.projectName}
                      </Badge>
                      {c.pageNumber && (
                        <Badge variant="outline" className="text-[10px]">
                          Page {c.pageNumber}
                        </Badge>
                      )}
                      {c.sectionRef && !c.pageNumber && (
                        <Badge variant="outline" className="text-[10px]">
                          {c.sectionRef}
                        </Badge>
                      )}
                    </div>
                  </div>
                  {c.originalFilename && (
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      File: {c.originalFilename}
                    </p>
                  )}
                  <p className="mt-1.5 border-l-2 border-accent/40 pl-2 text-[11px] italic text-muted-foreground">
                    &ldquo;{c.excerpt}&rdquo;
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}

        {followUps.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {followUps.map((f) => (
              <button
                key={f}
                onClick={() => onAsk(f)}
                className={cn(
                  'glass-subtle rounded-full px-3 py-1 text-xs text-[#A8B4D6]',
                  'transition-colors hover:border-[rgba(35,217,245,0.45)] hover:text-[#23D9F5]'
                )}
              >
                {f}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
