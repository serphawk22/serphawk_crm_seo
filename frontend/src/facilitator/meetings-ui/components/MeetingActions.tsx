/* eslint-disable react/no-unescaped-entities -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingActions.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { CheckCircle2, CircleSlash, Loader2, MoreHorizontal, Pencil, RotateCcw, Trash2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import type { MeetingDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { Field } from '@/facilitator/ui/blocks/field';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/facilitator/ui/components/dialog';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/facilitator/ui/components/dropdown-menu';
import { useFacilitator } from '../provider';
import { useMeetingCache, useNow, useOrgSettings } from '../hooks';
import { errorMessage } from '../lib/format';

type DialogKind = 'complete' | 'cancel' | 'delete' | null;
const UNDO_WINDOW_MS = 24 * 60 * 60 * 1000;

export function MeetingActions({ meeting }: { meeting: MeetingDto }) {
  const { navigate, paths } = useFacilitator();
  const [open, setOpen] = useState<DialogKind>(null);
  const now = useNow();
  const cache = useMeetingCache();
  const { client } = useFacilitator();

  const started = new Date(meeting.startAt).getTime() <= now;
  const scheduled = meeting.status === 'SCHEDULED';
  const canUndoComplete =
    meeting.status === 'COMPLETED' && meeting.can.update && !!meeting.completedAt && now - new Date(meeting.completedAt).getTime() < UNDO_WINDOW_MS;
  const canReinstate = meeting.status === 'CANCELLED' && meeting.can.reinstate;

  const reinstate = useMutation({
    mutationFn: () => client.meetings.reinstate(meeting.id, meeting.version),
    onSuccess: (m) => {
      cache.put(m);
      toast.success(meeting.status === 'CANCELLED' ? 'Meeting reinstated' : 'Marked as scheduled again');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const hasMenu = (scheduled && meeting.can.update) || canUndoComplete || canReinstate || meeting.can.delete;

  return (
    <>
      {meeting.can.update && (
        <Button variant="outline" onClick={() => navigate(paths.editMeeting(meeting.id))}>
          <Pencil /> Edit
        </Button>
      )}
      {scheduled && meeting.can.update && started && (
        <Button variant="outline" onClick={() => setOpen('complete')}>
          <CheckCircle2 /> Mark completed
        </Button>
      )}
      {hasMenu && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="More actions">
              <MoreHorizontal />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            {scheduled && meeting.can.update && (
              <DropdownMenuItem disabled={!started} onSelect={() => setOpen('complete')}>
                <CheckCircle2 /> Mark completed{!started && ' (after start)'}
              </DropdownMenuItem>
            )}
            {scheduled && meeting.can.update && (
              <DropdownMenuItem onSelect={() => setOpen('cancel')}>
                <CircleSlash /> Cancel meeting
              </DropdownMenuItem>
            )}
            {(canReinstate || canUndoComplete) && (
              <DropdownMenuItem onSelect={() => reinstate.mutate()}>
                <RotateCcw /> {canReinstate ? 'Reinstate meeting' : 'Undo completion'}
              </DropdownMenuItem>
            )}
            {meeting.can.delete && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive" onSelect={() => setOpen('delete')}>
                  <Trash2 /> Delete
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}

      {open === 'complete' && <CompleteDialog meeting={meeting} onClose={() => setOpen(null)} />}
      {open === 'cancel' && <CancelDialog meeting={meeting} onClose={() => setOpen(null)} />}
      {open === 'delete' && <DeleteDialog meeting={meeting} onClose={() => setOpen(null)} />}
    </>
  );
}

function CompleteDialog({ meeting, onClose }: { meeting: MeetingDto; onClose: () => void }) {
  const { client } = useFacilitator();
  const settings = useOrgSettings();
  const cache = useMeetingCache();
  const [outcome, setOutcome] = useState(meeting.outcome ?? '');
  const [notes, setNotes] = useState(meeting.outcomeNotes ?? '');
  const complete = useMutation({
    mutationFn: () =>
      client.meetings.complete(meeting.id, { version: meeting.version, outcome: outcome || null, outcomeNotes: notes.trim() || null }),
    onSuccess: (m) => {
      cache.put(m);
      toast.success('Meeting marked as completed');
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Mark as completed</DialogTitle>
          <DialogDescription>Record how it went. Detailed notes and minutes come with the notes feature.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <Field id="outcome" label="Outcome">
            <select id="outcome" className="h-9 rounded-md border bg-transparent px-3 text-sm" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="">Not set</option>
              {settings.data?.outcomeOptions.map((o) => (
                <option key={o.key} value={o.key}>
                  {o.label}
                </option>
              ))}
            </select>
          </Field>
          <Field id="outcomeNotes" label="Outcome notes">
            <Textarea id="outcomeNotes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Back
          </Button>
          <Button onClick={() => complete.mutate()} disabled={complete.isPending}>
            {complete.isPending && <Loader2 className="animate-spin" />}
            Mark completed
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function CancelDialog({ meeting, onClose }: { meeting: MeetingDto; onClose: () => void }) {
  const { client } = useFacilitator();
  const cache = useMeetingCache();
  const [reason, setReason] = useState('');
  const invited = meeting.participants.filter((p) => p.role !== 'ORGANIZER' && p.sendInvite).length;
  const cancel = useMutation({
    mutationFn: () => client.meetings.cancel(meeting.id, { version: meeting.version, reason: reason.trim() }),
    onSuccess: (m) => {
      cache.put(m);
      toast.success('Meeting cancelled');
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Cancel “{meeting.title}”?</DialogTitle>
          <DialogDescription>
            {invited > 0
              ? `${invited} participant${invited === 1 ? '' : 's'} will be notified once email notifications are enabled.`
              : 'The meeting stays in history as cancelled.'}
          </DialogDescription>
        </DialogHeader>
        <Field id="cancelReason" label="Reason" hint="Shown on the meeting and in the activity log.">
          <Textarea id="cancelReason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
        </Field>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Keep meeting
          </Button>
          <Button variant="destructive" onClick={() => cancel.mutate()} disabled={!reason.trim() || cancel.isPending}>
            {cancel.isPending && <Loader2 className="animate-spin" />}
            Cancel meeting
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function DeleteDialog({ meeting, onClose }: { meeting: MeetingDto; onClose: () => void }) {
  const { client, navigate, paths } = useFacilitator();
  const cache = useMeetingCache();
  const remove = useMutation({
    mutationFn: () => client.meetings.remove(meeting.id),
    onSuccess: () => {
      cache.drop(meeting.id);
      toast.success('Meeting deleted');
      onClose();
      navigate(paths.meetings());
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete “{meeting.title}”?</DialogTitle>
          <DialogDescription>
            It disappears from lists and calendars. Prefer <strong>Cancel</strong> if the meeting simply isn't happening — cancelled meetings stay in the customer's history.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Back
          </Button>
          <Button variant="destructive" onClick={() => remove.mutate()} disabled={remove.isPending}>
            {remove.isPending && <Loader2 className="animate-spin" />}
            Delete meeting
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
