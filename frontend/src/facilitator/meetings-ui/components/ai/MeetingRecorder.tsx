// Copied from the Facilitator repo (packages/meetings-ui/src/components/ai/MeetingRecorder.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useState, useSyncExternalStore } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Loader2, Mic, MonitorSpeaker, Pause, Play, Square, Trash2, Upload } from 'lucide-react-fac';
import { toast } from 'sonner';
import type { MeetingDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Checkbox } from '@/facilitator/ui/components/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/facilitator/ui/components/dialog';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { meetingKeys, useOrgSettings } from '../../hooks';
import { errorMessage } from '../../lib/format';
import {
  meetingRecorder,
  recorderSupported,
  tabAudioSupported,
  type RecorderMode,
  type SavedRecording,
  type UploadFn,
} from '../../lib/meeting-recorder';

export function useRecorderState() {
  return useSyncExternalStore(meetingRecorder.subscribe, meetingRecorder.getState, meetingRecorder.getState);
}

const clock = (ms: number) => {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, '0');
  const ss = String(s % 60).padStart(2, '0');
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
};

function useAiOverview(meetingId: string) {
  const { client } = useFacilitator();
  return useQuery({ queryKey: meetingKeys.ai(meetingId), queryFn: () => client.ai.overview(meetingId), staleTime: 30_000 });
}

function useUploader(): UploadFn {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const settings = useOrgSettings();
  return async (blob, info, onProgress) => {
    const file = new File([blob], info.filename, { type: info.mimeType });
    await client.ai.uploadRecording(info.meetingId, file, onProgress, { source: 'RECORDER', durationSec: info.durationSec });
    void qc.invalidateQueries({ queryKey: meetingKeys.ai(info.meetingId) });
    const s = settings.data;
    toast.success(
      s?.aiAutoSummarize && s.aiAutoApplyMinutes
        ? 'Recording saved. The transcript, summary, notes and minutes will appear here in a few minutes.'
        : 'Recording saved. It is being transcribed in the background.',
      { duration: 8000 },
    );
  };
}

/** Header button: pick microphone or call audio, confirm consent, start. */
export function RecordMeetingButton({ meeting }: { meeting: MeetingDto }) {
  const state = useRecorderState();
  const overview = useAiOverview(meeting.id);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<RecorderMode>(tabAudioSupported() && meeting.locationType !== 'IN_PERSON' ? 'tab' : 'mic');
  const [consent, setConsent] = useState(false);
  const o = overview.data;

  if (!recorderSupported() || meeting.status === 'CANCELLED') return null;
  if (overview.isError) {
    const msg = errorMessage(overview.error);
    return (
      <Button
        variant="outline"
        onClick={() => void overview.refetch()}
        title={`Recording status unavailable: ${msg}. Click to retry.`}
      >
        <AlertTriangle className="text-amber-500" /> Record unavailable
      </Button>
    );
  }
  if (!o || !o.enabled || !o.configured || !o.recordingEnabled || !o.canGenerate) return null;
  if (meetingRecorder.active && state.meetingId === meeting.id) return null; // the bar below has the controls
  const busyElsewhere = meetingRecorder.active && state.meetingId !== meeting.id;

  const start = async () => {
    setOpen(false);
    setConsent(false);
    await meetingRecorder.start(meeting.id, meeting.title, mode);
  };

  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)} disabled={busyElsewhere} title={busyElsewhere ? 'Another meeting is being recorded' : undefined}>
        <Mic className="text-red-600" /> Record
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Record this meeting</DialogTitle>
            <DialogDescription>
              When you stop, the recording is transcribed and AI writes the summary, notes and minutes for you to review. You can keep using the
              meeting page (notes, other tabs) while it records.
            </DialogDescription>
          </DialogHeader>
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium">What to record</legend>
            <ModeOption
              checked={mode === 'tab'}
              disabled={!tabAudioSupported()}
              onSelect={() => setMode('tab')}
              icon={<MonitorSpeaker className="size-4" />}
              title="Online call (Zoom, Meet, Teams in the browser)"
              text={'Your microphone plus the call\'s audio. Next, pick the call\'s browser tab and turn on "Share tab audio".'}
            />
            <ModeOption
              checked={mode === 'mic'}
              onSelect={() => setMode('mic')}
              icon={<Mic className="size-4" />}
              title="Microphone only"
              text="In-person meetings, or calls on speaker."
            />
          </fieldset>
          <label className="flex items-start gap-2 text-sm">
            <Checkbox checked={consent} onCheckedChange={(v) => setConsent(!!v)} aria-label="Participants consented" className="mt-0.5" />
            Everyone in this meeting agreed to be recorded and transcribed.
          </label>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button disabled={!consent} onClick={() => void start()}>
              <Mic /> Start recording
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function ModeOption({ checked, disabled, onSelect, icon, title, text }: { checked: boolean; disabled?: boolean; onSelect: () => void; icon: React.ReactNode; title: string; text: string }) {
  return (
    <label
      className={cn(
        'flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5 text-sm',
        checked && 'border-primary bg-primary/5',
        disabled && 'cursor-not-allowed opacity-50',
      )}
    >
      <input type="radio" name="record-mode" className="mt-1" checked={checked} disabled={disabled} onChange={onSelect} />
      <span className="grid gap-0.5">
        <span className="flex items-center gap-1.5 font-medium">
          {icon} {title}
        </span>
        <span className="text-muted-foreground">{text}</span>
      </span>
    </label>
  );
}

/** Below the meeting header, on every tab: live controls, upload progress, or recovery of a saved recording. */
export function RecordingBar({ meeting }: { meeting: MeetingDto }) {
  const state = useRecorderState();
  const upload = useUploader();
  const { Link, paths } = useFacilitator();
  const [saved, setSaved] = useState<SavedRecording | null>(null);
  const mine = state.meetingId === meeting.id;

  useEffect(() => {
    if (meetingRecorder.active || !recorderSupported()) return;
    let cancelled = false;
    void meetingRecorder.findSaved(meeting.id).then((r) => !cancelled && setSaved(r));
    return () => {
      cancelled = true;
    };
  }, [meeting.id, state.status]);

  if (meetingRecorder.active && !mine) {
    return (
      <Bar tone="muted">
        <span className="size-2 animate-pulse rounded-full bg-red-600" aria-hidden />
        <span className="flex-1">
          Recording <Link to={paths.meeting(state.meetingId!)} className="font-medium underline underline-offset-2">{state.meetingTitle}</Link> · {clock(state.elapsedMs)}
        </span>
      </Bar>
    );
  }

  if (mine && (state.status === 'recording' || state.status === 'paused' || state.status === 'starting')) {
    const paused = state.status === 'paused';
    return (
      <Bar tone="live">
        <span className={cn('size-2.5 rounded-full bg-red-600', !paused && 'animate-pulse')} aria-hidden />
        <span className="flex-1" role="status" aria-live="polite">
          <span className="font-medium">{state.status === 'starting' ? 'Starting…' : paused ? 'Paused' : 'Recording'}</span>
          <span className="ml-2 tabular-nums">{clock(state.elapsedMs)}</span>
          <span className="ml-2 hidden text-muted-foreground sm:inline">
            {state.mode === 'tab' ? (state.tabAudioLost ? '· call audio stopped, microphone only' : '· microphone + call audio') : '· microphone'}
          </span>
        </span>
        {state.status !== 'starting' && (
          <>
            <Button size="sm" variant="outline" onClick={() => (paused ? meetingRecorder.resume() : meetingRecorder.pause())}>
              {paused ? <Play /> : <Pause />} {paused ? 'Resume' : 'Pause'}
            </Button>
            <Button size="sm" onClick={() => void meetingRecorder.stopAndUpload(upload)}>
              <Square /> Stop &amp; write minutes
            </Button>
          </>
        )}
      </Bar>
    );
  }

  if (mine && (state.status === 'stopping' || state.status === 'uploading')) {
    const pct = Math.round((state.progress ?? 0) * 100);
    return (
      <Bar tone="muted">
        <Loader2 className="size-4 animate-spin" />
        <span className="flex-1">Saving the recording ({clock(state.elapsedMs)})… {state.status === 'uploading' && `${pct}%`}</span>
        <div className="h-1.5 w-32 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
          <div className="h-full bg-primary transition-all" style={{ width: `${pct}%` }} />
        </div>
      </Bar>
    );
  }

  if (mine && state.status === 'error') {
    return (
      <Bar tone="error">
        <span className="flex-1" role="alert">
          {state.error}
        </span>
        <Button size="sm" variant="outline" onClick={() => meetingRecorder.dismissError()}>
          Dismiss
        </Button>
      </Bar>
    );
  }

  if (saved) {
    return (
      <Bar tone="muted">
        <Upload className="size-4" />
        <span className="flex-1">
          An unfinished recording of this meeting ({clock(saved.durationMs)}, started {new Date(saved.startedAt).toLocaleString()}) is saved in this browser.
        </span>
        <Button
          size="sm"
          onClick={() => {
            const s = saved;
            setSaved(null);
            void meetingRecorder.uploadSaved(s, upload);
          }}
        >
          <Upload /> Upload &amp; write minutes
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            if (!window.confirm('Delete this recording? It cannot be recovered.')) return;
            setSaved(null);
            void meetingRecorder.discard(meeting.id);
          }}
        >
          <Trash2 /> Discard
        </Button>
      </Bar>
    );
  }
  return null;
}

function Bar({ tone, children }: { tone: 'live' | 'muted' | 'error'; children: React.ReactNode }) {
  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-3 rounded-lg border px-4 py-2.5 text-sm',
        tone === 'live' && 'border-red-200 bg-red-50/60 dark:border-red-900 dark:bg-red-950/30',
        tone === 'muted' && 'bg-muted/40',
        tone === 'error' && 'border-destructive/40 bg-destructive/10 text-destructive',
      )}
    >
      {children}
    </div>
  );
}
