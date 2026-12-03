/* eslint-disable react-hooks/set-state-in-effect, react/no-unescaped-entities -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/ai/AiPanel.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Download, FileAudio, FileText, Info, Loader2, Pause, Play, Plus, Sparkles, Trash2, Upload } from 'lucide-react-fac';
import { toast } from 'sonner';
import {
  MAX_RECORDING_BYTES,
  PRIORITIES,
  PRIORITY_LABELS,
  RECORDING_MIME_TYPES,
  type AiOverviewDto,
  type AiSummaryDto,
  type MeetingDto,
  type Priority,
  type RecallBotDto,
  type RecordingDto,
  type SummaryDraft,
  type SummarySource,
  type TranscriptDto,
} from '@/facilitator/shared';
import { formatPlaybackError, isRecordingPlayable, isSignedUrlExpired } from './recording-playback';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Checkbox } from '@/facilitator/ui/components/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/facilitator/ui/components/dialog';
import { Input } from '@/facilitator/ui/components/input';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/facilitator/ui/components/tooltip';
import { ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { meetingKeys, useActiveUsers, useOrgSettings } from '../../hooks';
import { errorMessage, formatDateTime } from '../../lib/format';
import { selectClass } from '../tasks/task-badges';

const aiKey = meetingKeys.ai;
const ACTIVE_BOT_STATUSES = new Set(['STARTING', 'JOINING', 'RECORDING', 'PROCESSING']);
const busy = (o?: AiOverviewDto) =>
  !!o &&
  (o.summaries.some((s) => s.status === 'PENDING' || s.status === 'PROCESSING') ||
    o.recordings.some((r) => r.status === 'UPLOADED' || r.status === 'PROCESSING') ||
    (!!o.recallBot &&
      (ACTIVE_BOT_STATUSES.has(o.recallBot.status) ||
        o.recallBot.recordingStatus === 'PROCESSING' ||
        o.recallBot.transcriptStatus === 'PROCESSING')));

/** "AI summary" tab (Ticket 7): sources → generate → review/edit draft → save into minutes. */
export function AiPanel({ meeting, onSaved }: { meeting: MeetingDto; onSaved?: () => void }) {
  const { client } = useFacilitator();
  const overview = useQuery({
    queryKey: aiKey(meeting.id),
    queryFn: () => client.ai.overview(meeting.id),
    refetchInterval: (q) => (busy(q.state.data) ? 2500 : false),
  });
  if (overview.isPending) return <TableSkeleton rows={4} />;
  if (overview.isError) return <ErrorState error={overview.error} onRetry={() => overview.refetch()} />;
  const o = overview.data;

  if (!o.enabled) {
    return <Notice title="AI features are turned off" text="An admin can turn on AI summaries in Settings." />;
  }
  if (!o.configured) {
    return <Notice title="AI isn't set up on this server yet" text="Add OPENAI_API_KEY and OPENAI_SUMMARY_MODEL to the API environment, then restart it." />;
  }
  return (
    <div className="grid gap-6">
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="grid content-start gap-6 lg:col-span-2">
          {o.recallEnabled && <RecallBotCard meeting={meeting} bot={o.recallBot ?? null} canGenerate={o.canGenerate} />}
          <GenerateCard meeting={meeting} overview={o} />
          <SourcesCard meeting={meeting} overview={o} />
        </div>
        <div className="lg:col-span-3">
          <SummaryCard meeting={meeting} overview={o} onSaved={onSaved} />
        </div>
      </div>
    </div>
  );
}

const BOT_STATUS_LABEL: Record<RecallBotDto['status'], string> = {
  STARTING: 'Starting bot…',
  JOINING: 'Joining meeting…',
  RECORDING: 'Recording in call',
  PROCESSING: 'Processing recording…',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
};

const ARTIFACT_STATUS_LABEL: Record<string, string> = {
  NONE: 'Pending',
  PROCESSING: 'Processing…',
  DONE: 'Ready',
  FAILED: 'Failed',
  FALLBACK_OPENAI: 'OpenAI fallback queued',
};

function RecallBotCard({ meeting, bot, canGenerate }: { meeting: MeetingDto; bot: RecallBotDto | null; canGenerate: boolean }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [urlOverride, setUrlOverride] = useState(meeting.meetingUrl ?? '');
  useEffect(() => {
    setUrlOverride(meeting.meetingUrl ?? '');
  }, [meeting.meetingUrl]);

  const isActive = !!bot && ACTIVE_BOT_STATUSES.has(bot.status);
  const canLaunch = canGenerate && meeting.status !== 'CANCELLED' && !isActive && !!urlOverride.trim();

  const launch = useMutation({
    mutationFn: () => client.ai.launchBot(meeting.id, { meetingUrl: urlOverride.trim() || undefined }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: aiKey(meeting.id) });
      toast.success(res.alreadyActive ? 'Meeting bot is already active' : 'Sending meeting bot…');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const cancel = useMutation({
    mutationFn: () => client.ai.cancelBot(meeting.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meeting.id) });
      toast.success('Meeting bot cancelled');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-2">
          <span>Meeting bot (Recall.ai)</span>
          {bot && (
            <span className={cn('text-xs font-medium', bot.status === 'FAILED' ? 'text-destructive' : 'text-muted-foreground')}>
              {BOT_STATUS_LABEL[bot.status] ?? bot.status}
            </span>
          )}
        </CardTitle>
        <CardDescription>
          Optionally send an online meeting bot to record and transcribe this call. Browser recording remains available independently.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        {bot && (
          <div className="grid gap-1 rounded-md border px-3 py-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">Recording</span>
              <span className="font-medium">{ARTIFACT_STATUS_LABEL[bot.recordingStatus] ?? bot.recordingStatus}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">Transcript</span>
              <span className="font-medium">{ARTIFACT_STATUS_LABEL[bot.transcriptStatus] ?? bot.transcriptStatus}</span>
            </div>
            {bot.error && <p className="mt-1 text-destructive">{bot.error}</p>}
          </div>
        )}
        {canGenerate && !isActive && (
          <Input
            type="url"
            value={urlOverride}
            onChange={(e) => setUrlOverride(e.target.value)}
            placeholder="https://meet.google.com/..."
            aria-label="Online meeting URL for bot"
          />
        )}
        {canGenerate && (
          <div className="flex flex-wrap gap-2">
            {!isActive ? (
              <Button onClick={() => launch.mutate()} disabled={!canLaunch || launch.isPending}>
                {launch.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
                {bot?.status === 'FAILED' || bot?.status === 'CANCELLED' ? 'Retry meeting bot' : 'Send meeting bot'}
              </Button>
            ) : (
              <Button variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
                {cancel.isPending && <Loader2 className="animate-spin" />}
                Cancel bot
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Notice({ title, text }: { title: string; text: string }) {
  return (
    <Card>
      <CardContent className="flex items-start gap-3 pt-6">
        <Sparkles className="mt-0.5 size-5 text-muted-foreground" />
        <div>
          <p className="font-medium">{title}</p>
          <p className="text-sm text-muted-foreground">{text}</p>
        </div>
      </CardContent>
    </Card>
  );
}

// ───────────── Generate ─────────────

function GenerateCard({ meeting, overview: o }: { meeting: MeetingDto; overview: AiOverviewDto }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [notes, setNotes] = useState(o.hasNotes);
  const [transcript, setTranscript] = useState(o.transcripts.length > 0);
  const [transcriptId, setTranscriptId] = useState(o.transcripts[0]?.id ?? '');
  useEffect(() => {
    if (o.transcripts.length && !transcriptId) {
      setTranscriptId(o.transcripts[0]!.id);
      setTranscript(true);
    }
  }, [o.transcripts, transcriptId]);
  useEffect(() => setNotes((n) => n || o.hasNotes), [o.hasNotes]);

  const generate = useMutation({
    mutationFn: () => {
      const sources: SummarySource[] = [...(notes ? (['NOTES'] as const) : []), ...(transcript ? (['TRANSCRIPT'] as const) : [])];
      return client.ai.requestSummary(meeting.id, { sources, transcriptId: transcript ? transcriptId || undefined : undefined });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meeting.id) });
      toast.success('Generating summary…');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const processing = o.summaries.some((s) => s.status === 'PENDING' || s.status === 'PROCESSING');
  const settings = useOrgSettings();
  const auto = !!settings.data?.aiAutoSummarize && !!settings.data.aiAutoApplyMinutes;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Sparkles className="size-4 text-violet-500" /> Generate a summary
        </CardTitle>
        <CardDescription>
          {auto
            ? 'Happens automatically after the meeting (from the recording, or from the notes 30 minutes after it ends). Generate one yourself any time.'
            : 'Summary, decisions and action items as an editable draft. Nothing is saved until you choose to.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={notes} disabled={!o.hasNotes} onCheckedChange={(v) => setNotes(!!v)} aria-label="Use meeting notes" />
          Meeting notes {!o.hasNotes && <span className="text-xs text-muted-foreground">(none yet)</span>}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={transcript} disabled={!o.transcripts.length} onCheckedChange={(v) => setTranscript(!!v)} aria-label="Use transcript" />
          Transcript {!o.transcripts.length && <span className="text-xs text-muted-foreground">(add one below)</span>}
        </label>
        {transcript && o.transcripts.length > 1 && (
          <select aria-label="Transcript to use" className={cn(selectClass, 'h-9')} value={transcriptId} onChange={(e) => setTranscriptId(e.target.value)}>
            {o.transcripts.map((t) => (
              <option key={t.id} value={t.id} disabled={!t.text.trim()}>
                {SOURCE_LABEL[t.source]} · {new Date(t.createdAt).toLocaleString()} · {t.text.trim() ? `${t.text.length.toLocaleString()} chars` : 'empty'}
              </option>
            ))}
          </select>
        )}
        {o.canGenerate ? (
          <Button onClick={() => generate.mutate()} disabled={(!notes && !transcript) || generate.isPending || processing}>
            {generate.isPending || processing ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {processing ? 'Generating…' : o.summaries.length ? 'Generate new version' : 'Generate summary'}
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">Only people who can edit this meeting's notes can generate summaries.</p>
        )}
      </CardContent>
    </Card>
  );
}

// ───────────── Sources: transcripts & recordings ─────────────

const SOURCE_LABEL: Record<TranscriptDto['source'], string> = { RECORDING: 'From recording', PASTE: 'Pasted', UPLOAD_TEXT: 'Uploaded file' };
const STATUS_LABEL: Record<string, string> = {
  UPLOADED: 'Waiting to transcribe…',
  PROCESSING: 'Transcribing…',
  FAILED: 'Failed',
  EXPIRED: 'Audio deleted (retention)',
};

/** "1:29" / "12:05" / "1:02:03" */
const clock = (sec: number | null) => {
  if (sec == null) return null;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = String(sec % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
};

function RecordingPlaybackControls({ meetingId, recording }: { meetingId: string; recording: RecordingDto }) {
  const { client } = useFacilitator();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [urlState, setUrlState] = useState<{ url: string; fetchedAt: number; expiresInSec: number } | null>(null);
  const [loadingPlay, setLoadingPlay] = useState(false);
  const [loadingDownload, setLoadingDownload] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const retriedRef = useRef(false);
  const pendingPlayRef = useRef(false);

  useEffect(() => {
    if (!urlState || !pendingPlayRef.current || !audioRef.current) return;
    pendingPlayRef.current = false;
    void audioRef.current.play().catch((err) => setError(formatPlaybackError(err)));
  }, [urlState]);

  if (!isRecordingPlayable(recording.status)) return null;

  const fetchSignedUrl = async (forceRefresh = false): Promise<string> => {
    if (!forceRefresh && urlState && !isSignedUrlExpired(urlState.fetchedAt, urlState.expiresInSec)) {
      return urlState.url;
    }
    const res = await client.ai.getRecordingDownloadUrl(meetingId, recording.id);
    setUrlState({ url: res.downloadUrl, fetchedAt: Date.now(), expiresInSec: res.expiresInSec });
    return res.downloadUrl;
  };

  const handleTogglePlay = async () => {
    setError(null);
    if (audioRef.current && urlState && !isSignedUrlExpired(urlState.fetchedAt, urlState.expiresInSec)) {
      if (audioRef.current.paused) {
        await audioRef.current.play().catch((err) => setError(formatPlaybackError(err)));
      } else {
        audioRef.current.pause();
      }
      return;
    }
    setLoadingPlay(true);
    try {
      retriedRef.current = false;
      pendingPlayRef.current = true;
      await fetchSignedUrl(true);
    } catch (err) {
      pendingPlayRef.current = false;
      setError(formatPlaybackError(err));
    } finally {
      setLoadingPlay(false);
    }
  };

  const handleAudioError = async () => {
    if (retriedRef.current) {
      setPlaying(false);
      setError('Playback failed. The download link may have expired — click Play to retry.');
      return;
    }
    retriedRef.current = true;
    setLoadingPlay(true);
    try {
      pendingPlayRef.current = true;
      await fetchSignedUrl(true);
    } catch (err) {
      pendingPlayRef.current = false;
      setPlaying(false);
      setError(formatPlaybackError(err));
    } finally {
      setLoadingPlay(false);
    }
  };

  const handleDownload = async () => {
    setError(null);
    setLoadingDownload(true);
    try {
      const freshUrl = await fetchSignedUrl(true);
      const a = document.createElement('a');
      a.href = freshUrl;
      a.download = recording.filename;
      a.rel = 'noopener noreferrer';
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (err) {
      setError(formatPlaybackError(err));
    } finally {
      setLoadingDownload(false);
    }
  };

  return (
    <div className="grid gap-1.5 pt-1">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" disabled={loadingPlay} onClick={() => void handleTogglePlay()}>
          {loadingPlay ? <Loader2 className="animate-spin" /> : playing ? <Pause /> : <Play />}
          {loadingPlay ? 'Loading…' : playing ? 'Pause' : 'Play'}
        </Button>
        <Button size="sm" variant="ghost" disabled={loadingDownload} onClick={() => void handleDownload()}>
          {loadingDownload ? <Loader2 className="animate-spin" /> : <Download />}
          Download
        </Button>
      </div>
      {urlState && (
        <audio
          ref={audioRef}
          controls
          preload="metadata"
          src={urlState.url}
          className="h-9 w-full"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onError={() => void handleAudioError()}
        />
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

/**
 * One row per recording (with its transcript, status or failure reason), then pasted/uploaded
 * transcripts. Everything readable without hovering, so nothing is hidden on narrow screens.
 */
function SourcesCard({ meeting, overview: o }: { meeting: MeetingDto; overview: AiOverviewDto }) {
  const { currentUser } = useFacilitator();
  const tz = currentUser.timezone || 'UTC';
  const [viewing, setViewing] = useState<TranscriptDto | null>(null);
  const [adding, setAdding] = useState(false);
  const byRecording = new Map(o.transcripts.filter((t) => t.recordingId).map((t) => [t.recordingId!, t]));
  const otherTranscripts = o.transcripts.filter((t) => !t.recordingId || !o.recordings.some((r) => r.id === t.recordingId));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Transcripts &amp; recordings</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        {o.transcripts.length === 0 && o.recordings.length === 0 && <p className="text-sm text-muted-foreground">No recordings or transcripts yet.</p>}
        <ul className="grid gap-2">
          {o.recordings.map((r) => {
            const found = byRecording.get(r.id);
            // Older recordings may have an empty transcript (silence): treat as "no speech".
            const t = found?.text.trim() ? found : undefined;
            const silent = !!found && !t;
            const working =
              r.status === 'PROCESSING' ||
              (r.status === 'UPLOADED' && !found && r.source !== 'BOT') ||
              (r.source === 'BOT' && r.status === 'UPLOADED' && !found && o.recallBot?.transcriptStatus === 'PROCESSING');
            const failed = r.status === 'FAILED';
            const length = clock(r.durationSec);
            return (
              <li key={r.id} className={cn('grid gap-1.5 rounded-md border px-3 py-2.5 text-sm', failed && 'border-destructive/30 bg-destructive/5')}>
                <div className="flex items-start gap-2">
                  {working ? <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin" /> : <FileAudio className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">
                      {r.source === 'RECORDER' ? 'Recorded here' : r.source === 'BOT' ? 'Meeting bot recording' : r.filename}
                      {length && <span className="font-normal text-muted-foreground"> · {length}</span>}
                    </p>
                    <p className="text-xs text-muted-foreground">{formatDateTime(r.createdAt, tz)}</p>
                  </div>
                  {t ? (
                    <Button size="sm" variant="outline" className="shrink-0" onClick={() => setViewing(t)}>
                      <FileText /> View transcript
                    </Button>
                  ) : (
                    <span className={cn('shrink-0 text-xs', failed ? 'font-medium text-destructive' : 'text-muted-foreground')}>
                      {silent ? 'No speech detected' : (STATUS_LABEL[r.status] ?? r.status)}
                    </span>
                  )}
                </div>
                {failed && r.error && <p className="text-xs text-destructive">{r.error}</p>}
                <RecordingPlaybackControls meetingId={meeting.id} recording={r} />
                {t && (
                  <p className="line-clamp-2 text-xs text-muted-foreground">
                    {t.edited && <span className="font-medium">Edited · </span>}
                    {t.text}
                  </p>
                )}
              </li>
            );
          })}
          {otherTranscripts.map((t) => (
            <li key={t.id} className="grid gap-1.5 rounded-md border px-3 py-2.5 text-sm">
              <div className="flex items-start gap-2">
                <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {SOURCE_LABEL[t.source]} transcript
                    {t.edited && <span className="font-normal text-muted-foreground"> · edited</span>}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {formatDateTime(t.createdAt, tz)} · {t.text.length.toLocaleString()} characters
                  </p>
                </div>
                <Button size="sm" variant="outline" className="shrink-0" onClick={() => setViewing(t)}>
                  <FileText /> View transcript
                </Button>
              </div>
              <p className="line-clamp-2 text-xs text-muted-foreground">{t.text}</p>
            </li>
          ))}
        </ul>
        {o.canGenerate && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => setAdding(true)}>
              <FileText /> Add transcript
            </Button>
            {o.recordingEnabled && <RecordingUpload meetingId={meeting.id} />}
          </div>
        )}
      </CardContent>
      <TranscriptDialog meetingId={meeting.id} transcript={viewing} canEdit={o.canGenerate} onClose={() => setViewing(null)} />
      <AddTranscriptDialog meetingId={meeting.id} open={adding} onClose={() => setAdding(false)} />
    </Card>
  );
}

function AddTranscriptDialog({ meetingId, open, onClose }: { meetingId: string; open: boolean; onClose: () => void }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const [filename, setFilename] = useState<string | undefined>();
  const add = useMutation({
    mutationFn: () => client.ai.addTranscript(meetingId, { source: filename ? 'UPLOAD_TEXT' : 'PASTE', text, filename }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meetingId) });
      setText('');
      setFilename(undefined);
      onClose();
      toast.success('Transcript added');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-xl max-h-[85vh] flex flex-col">
        <DialogHeader className="shrink-0">
          <DialogTitle>Add a transcript</DialogTitle>
          <DialogDescription>Paste text, or upload a .txt, .vtt or .srt file (timestamps are removed).</DialogDescription>
        </DialogHeader>
        <div className="flex-1 min-h-0 overflow-y-auto py-1 pr-1">
          <Textarea
            aria-label="Transcript text"
            rows={10}
            value={text}
            placeholder="Riya: Thanks for joining…"
            onChange={(e) => setText(e.target.value)}
            className="w-full resize-y min-h-[160px] max-h-[45vh]"
          />
        </div>
        <label className="inline-flex w-fit cursor-pointer items-center gap-2 text-sm text-primary shrink-0 pt-1">
          <Upload className="size-4" /> {filename ?? 'Upload a file instead'}
          <input
            type="file"
            accept=".txt,.vtt,.srt,text/plain,text/vtt"
            className="sr-only"
            aria-label="Transcript file"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              if (f.size > 2_000_000) return toast.error('That file is too large (max 2 MB of text)');
              setText(await f.text());
              setFilename(f.name);
            }}
          />
        </label>
        <DialogFooter className="shrink-0 mt-2">
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!text.trim() || add.isPending} onClick={() => add.mutate()}>
            {add.isPending && <Loader2 className="animate-spin" />}
            Add transcript
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function TranscriptDialog({ meetingId, transcript, canEdit, onClose }: { meetingId: string; transcript: TranscriptDto | null; canEdit: boolean; onClose: () => void }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [text, setText] = useState('');
  useEffect(() => setText(transcript?.text ?? ''), [transcript]);
  const save = useMutation({
    mutationFn: () => client.ai.editTranscript(meetingId, transcript!.id, text),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meetingId) });
      onClose();
      toast.success('Transcript saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => (client.ai as any).deleteTranscript(meetingId, transcript!.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meetingId) });
      onClose();
      toast.success('Transcript deleted');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open={!!transcript} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-2xl max-h-[85vh] flex flex-col">
        <DialogHeader className="shrink-0">
          <DialogTitle>Transcript</DialogTitle>
          <DialogDescription>
            {transcript
              ? `${SOURCE_LABEL[transcript.source]} · ${new Date(transcript.createdAt).toLocaleString()}${transcript.language ? ` · language: ${transcript.language}` : ''} · ${transcript.text.length.toLocaleString()} characters. `
              : ''}
            Fix recognition mistakes here, then generate a new summary.
          </DialogDescription>
        </DialogHeader>
        <div className="flex-1 min-h-0 overflow-y-auto py-1 pr-1">
          <Textarea aria-label="Transcript" rows={14} value={text} readOnly={!canEdit} onChange={(e) => setText(e.target.value)} className="w-full font-mono text-xs min-h-[220px] max-h-[50vh] resize-y" />
        </div>
        <DialogFooter className="shrink-0 mt-2 flex items-center justify-between gap-2">
          <div>
            {canEdit && (
              <Button
                variant="destructive"
                size="sm"
                disabled={remove.isPending || save.isPending}
                onClick={() => {
                  if (window.confirm('Are you sure you want to delete this transcript?')) {
                    remove.mutate();
                  }
                }}
              >
                {remove.isPending ? <Loader2 className="animate-spin size-4" /> : <Trash2 className="size-4 mr-1" />}
                Delete transcript
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" onClick={onClose}>
              Close
            </Button>
            {canEdit && (
              <Button disabled={!text.trim() || text === transcript?.text || save.isPending} onClick={() => save.mutate()}>
                {save.isPending && <Loader2 className="animate-spin" />}
                Save corrections
              </Button>
            )}
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RecordingUpload({ meetingId }: { meetingId: string }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const upload = useMutation({
    mutationFn: () => client.ai.uploadRecording(meetingId, file!, setProgress),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: aiKey(meetingId) });
      setOpen(false);
      setFile(null);
      setConsent(false);
      setProgress(null);
      toast.success('Uploaded. Transcribing in the background…');
    },
    onError: (e) => {
      setProgress(null);
      toast.error(errorMessage(e));
    },
  });
  const tooBig = !!file && file.size > MAX_RECORDING_BYTES;
  const badType = !!file && !!file.type && !(RECORDING_MIME_TYPES as readonly string[]).includes(file.type);
  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        <FileAudio /> Upload recording
      </Button>
      <Dialog open={open} onOpenChange={(v) => !upload.isPending && setOpen(v)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Upload a recording</DialogTitle>
            <DialogDescription>Audio or video up to {MAX_RECORDING_BYTES / 1024 / 1024} MB. It's transcribed in the background; the audio is deleted after your retention period.</DialogDescription>
          </DialogHeader>
          <Input type="file" aria-label="Recording file" accept="audio/*,video/mp4,video/webm,video/quicktime" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {tooBig && <p className="text-sm text-destructive">That file is larger than {MAX_RECORDING_BYTES / 1024 / 1024} MB.</p>}
          {badType && <p className="text-sm text-destructive">Unsupported file type ({file?.type}).</p>}
          <label className="flex items-start gap-2 text-sm">
            <Checkbox checked={consent} onCheckedChange={(v) => setConsent(!!v)} aria-label="Participants consented" className="mt-0.5" />
            Everyone in this recording agreed to be recorded and transcribed.
          </label>
          {progress !== null && (
            <div className="grid gap-1" role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
              <div className="h-2 overflow-hidden rounded-full bg-muted">
                <div className="h-full bg-primary transition-all" style={{ width: `${Math.round(progress * 100)}%` }} />
              </div>
              <span className="text-xs text-muted-foreground">{Math.round(progress * 100)}% uploaded</span>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" disabled={upload.isPending} onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button disabled={!file || !consent || tooBig || badType || upload.isPending} onClick={() => upload.mutate()}>
              {upload.isPending && <Loader2 className="animate-spin" />}
              Upload
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

// ───────────── Summary draft ─────────────

function SummaryCard({ meeting, overview: o, onSaved }: { meeting: MeetingDto; overview: AiOverviewDto; onSaved?: () => void }) {
  const { currentUser } = useFacilitator();
  const [selected, setSelected] = useState<string | null>(null);
  const s = o.summaries.find((x) => x.id === selected) ?? o.summaries[0];
  if (!s) {
    return (
      <Card className="h-full">
        <CardContent className="flex h-full min-h-48 flex-col items-center justify-center gap-2 pt-6 text-center text-sm text-muted-foreground">
          <Sparkles className="size-6" />
          No summary yet. Record the meeting (Record button above) or add a transcript, and the summary, notes and minutes are written
          automatically when it ends. You can also generate one yourself.
        </CardContent>
      </Card>
    );
  }
  const tz = currentUser.timezone || 'UTC';
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>AI summary</CardTitle>
        {o.summaries.length > 1 && (
          <select aria-label="Summary version" className={cn(selectClass, 'h-8')} value={s.id} onChange={(e) => setSelected(e.target.value)}>
            {o.summaries.map((x) => (
              <option key={x.id} value={x.id}>
                Version {x.version} · {formatDateTime(x.createdAt, tz)}
                {x.autoApplied ? ' · added automatically' : x.isSaved ? ' · saved' : x.edited ? ' · edited' : ''}
                {x.status === 'FAILED' ? ' · failed' : ''}
              </option>
            ))}
          </select>
        )}
      </CardHeader>
      <CardContent>
        {s.status === 'PENDING' || s.status === 'PROCESSING' ? (
          <div className="flex items-center gap-3 py-10 text-sm text-muted-foreground" role="status">
            <Loader2 className="size-5 animate-spin" /> Reading the {s.inputSources.map((x) => x.toLowerCase()).join(' and ')} and drafting a summary…
          </div>
        ) : s.status === 'FAILED' ? (
          <p className="flex items-center gap-2 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
            <AlertTriangle className="size-4" /> {s.error ?? 'The summary failed.'} Generate a new version to try again.
          </p>
        ) : (
          <DraftEditor key={`${s.id}:${s.edited}:${s.isSaved}`} meeting={meeting} summary={s} canEdit={o.canGenerate} onSaved={onSaved} />
        )}
      </CardContent>
    </Card>
  );
}

function normalizeDraft(draft?: SummaryDraft | null): SummaryDraft {
  return {
    summary: draft?.summary ?? '',
    keyDiscussionPoints: Array.isArray(draft?.keyDiscussionPoints) ? draft.keyDiscussionPoints : [],
    decisions: Array.isArray(draft?.decisions) ? draft.decisions : [],
    actionItems: Array.isArray(draft?.actionItems) ? draft.actionItems : [],
    openQuestions: Array.isArray(draft?.openQuestions) ? draft.openQuestions : [],
    suggestedOutcome: draft?.suggestedOutcome ?? null,
  };
}

function DraftEditor({ meeting, summary: s, canEdit, onSaved }: { meeting: MeetingDto; summary: AiSummaryDto; canEdit: boolean; onSaved?: () => void }) {
  const { client, currentUser } = useFacilitator();
  const qc = useQueryClient();
  const users = useActiveUsers(canEdit);
  const settings = useOrgSettings();
  const [d, setD] = useState<SummaryDraft>(() => normalizeDraft(s.draft));
  const dirty = useMemo(() => JSON.stringify(d) !== JSON.stringify(normalizeDraft(s.draft)), [d, s.draft]);
  const readOnly = !canEdit || s.isSaved;
  const refresh = () => qc.invalidateQueries({ queryKey: aiKey(meeting.id) });

  const saveDraft = useMutation({
    mutationFn: () => client.ai.updateDraft(meeting.id, s.id, d),
    onSuccess: () => {
      void refresh();
      toast.success('Draft saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const saveMinutes = useMutation({
    mutationFn: async () => {
      if (dirty) await client.ai.updateDraft(meeting.id, s.id, d);
      return client.ai.saveIntoMinutes(meeting.id, s.id);
    },
    onSuccess: () => {
      void refresh();
      void qc.invalidateQueries({ queryKey: meetingKeys.minutes(meeting.id) });
      toast.success('Saved into the minutes');
      onSaved?.();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const outcome = settings.data?.outcomeOptions.find((x) => x.key === d.suggestedOutcome);
  const set = <K extends keyof SummaryDraft>(k: K, v: SummaryDraft[K]) => setD((x) => ({ ...x, [k]: v }));
  const included = d.actionItems.filter((a) => a.include).length;

  return (
    <div className="grid gap-5">
      {s.isSaved && s.autoApplied && (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          Added to the notes and minutes automatically after the meeting
          {s.savedAt ? ` · ${formatDateTime(s.savedAt, currentUser.timezone || 'UTC')}` : ''}. Review and edit them on the Notes &amp; minutes tab;
          tasks are created only when you confirm an action item.
        </p>
      )}
      {s.isSaved && !s.autoApplied && (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          Saved into the minutes{s.savedBy ? ` by ${s.savedBy.name}` : ''}
          {s.savedAt ? ` · ${formatDateTime(s.savedAt, currentUser.timezone || 'UTC')}` : ''}. Generate a new version to start over.
        </p>
      )}
      <section className="grid gap-1.5">
        <h3 className="text-sm font-medium">Summary</h3>
        <Textarea aria-label="Summary" rows={5} value={d.summary} readOnly={readOnly} onChange={(e) => set('summary', e.target.value)} />
      </section>

      <EditableList title="Key discussion points" items={d.keyDiscussionPoints} readOnly={readOnly} onChange={(v) => set('keyDiscussionPoints', v)} />
      <EditableList title="Decisions" items={d.decisions} readOnly={readOnly} onChange={(v) => set('decisions', v)} />

      <section className="grid gap-2">
        <h3 className="text-sm font-medium">
          Action items <span className="font-normal text-muted-foreground">· {included} of {d.actionItems.length} will be added</span>
        </h3>
        {d.actionItems.length === 0 && <p className="text-sm text-muted-foreground">No action items found.</p>}
        <ul className="grid gap-2">
          {d.actionItems.map((a, i) => {
            const update = (patch: Partial<typeof a>) => set('actionItems', d.actionItems.map((x, j) => (j === i ? { ...x, ...patch } : x)));
            const unsure = a.ownerName && (!a.assigneeUserId || (a.assigneeConfidence ?? 0) < 0.75);
            return (
              <li key={i} className={cn('grid gap-2 rounded-lg border p-3', !a.include && 'opacity-60')}>
                <div className="flex items-start gap-2">
                  <Checkbox className="mt-2" checked={a.include} disabled={readOnly} aria-label={`Include ${a.title}`} onCheckedChange={(v) => update({ include: !!v })} />
                  <Input aria-label="Action item" value={a.title} readOnly={readOnly} onChange={(e) => update({ title: e.target.value })} />
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button variant="ghost" size="icon" className="size-9 shrink-0" aria-label="Why this item?">
                        <Info className="size-4" />
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-xs">“{a.evidence}”</TooltipContent>
                  </Tooltip>
                </div>
                <div className="flex flex-wrap items-center gap-2 pl-6">
                  <select
                    aria-label="Assignee"
                    className={cn(selectClass, unsure && 'border-amber-400')}
                    value={a.assigneeUserId ?? ''}
                    disabled={readOnly}
                    onChange={(e) => update({ assigneeUserId: e.target.value || null, assigneeConfidence: e.target.value ? 1 : null })}
                  >
                    <option value="">{a.ownerName ? `${a.ownerName} (not a user)` : 'Unassigned'}</option>
                    {(users.data ?? []).map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name}
                      </option>
                    ))}
                  </select>
                  <input
                    type="date"
                    aria-label="Due date"
                    className={selectClass}
                    value={a.dueDate ?? ''}
                    disabled={readOnly}
                    onChange={(e) => update({ dueDate: e.target.value || null })}
                  />
                  <select aria-label="Priority" className={selectClass} value={a.priority ?? 'MEDIUM'} disabled={readOnly} onChange={(e) => update({ priority: e.target.value as Priority })}>
                    {PRIORITIES.map((p) => (
                      <option key={p} value={p}>
                        {PRIORITY_LABELS[p]}
                      </option>
                    ))}
                  </select>
                  {a.dueDateText && <span className="text-xs text-muted-foreground">“{a.dueDateText}”</span>}
                  {unsure && (
                    <span className="inline-flex items-center gap-1 text-xs text-amber-700">
                      <AlertTriangle className="size-3" /> Check the owner: “{a.ownerName}”
                    </span>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>

      {d.openQuestions.length > 0 && (
        <section className="grid gap-1">
          <h3 className="text-sm font-medium">Open questions</h3>
          <ul className="list-disc pl-5 text-sm text-muted-foreground">
            {d.openQuestions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </section>
      )}
      {outcome && (
        <p className="text-sm">
          <span className="text-muted-foreground">Suggested outcome:</span> <span className="font-medium">{outcome.label}</span>
          {meeting.status === 'COMPLETED' && <span className="text-muted-foreground"> — set it on the Notes &amp; minutes tab.</span>}
        </p>
      )}

      {!readOnly && (
        <div className="flex flex-wrap justify-end gap-2 border-t pt-4">
          <Button variant="outline" disabled={!dirty || saveDraft.isPending} onClick={() => saveDraft.mutate()}>
            {saveDraft.isPending && <Loader2 className="animate-spin" />}
            Save draft
          </Button>
          <Button disabled={saveMinutes.isPending} onClick={() => saveMinutes.mutate()}>
            {saveMinutes.isPending && <Loader2 className="animate-spin" />}
            Save into minutes
          </Button>
        </div>
      )}
      <p className="text-xs text-muted-foreground">
        AI-generated draft ({s.model}). Check names, dates and commitments before saving.
      </p>
    </div>
  );
}

function EditableList({ title, items, readOnly, onChange }: { title: string; items: string[]; readOnly: boolean; onChange: (v: string[]) => void }) {
  return (
    <section className="grid gap-1.5">
      <h3 className="text-sm font-medium">{title}</h3>
      {items.length === 0 && <p className="text-sm text-muted-foreground">None.</p>}
      <ul className="grid gap-1.5" aria-label={title}>
        {items.map((text, i) => (
          <li key={i} className="flex gap-2">
            <Input aria-label={`${title} ${i + 1}`} value={text} readOnly={readOnly} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />
            {!readOnly && (
              <Button variant="ghost" size="icon" aria-label={`Remove ${title.toLowerCase()} ${i + 1}`} onClick={() => onChange(items.filter((_, j) => j !== i))}>
                <Trash2 className="size-4" />
              </Button>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <Button variant="ghost" size="sm" className="w-fit" onClick={() => onChange([...items, ''])}>
          <Plus /> Add
        </Button>
      )}
    </section>
  );
}
