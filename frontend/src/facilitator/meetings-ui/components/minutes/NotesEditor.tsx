/* eslint-disable react-hooks/exhaustive-deps -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/minutes/NotesEditor.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback, useEffect, useRef, useState } from 'react';
import { EditorContent, useEditor, useEditorState, type Editor, type JSONContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { Placeholder } from '@tiptap/extensions';
import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Bold, Check, Heading2, Italic, List, ListOrdered, Loader2, RefreshCw } from 'lucide-react-fac';
import { ApiError } from '@/facilitator/sdk';
import type { MeetingNotesDto, TipTapDoc } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Skeleton } from '@/facilitator/ui/components/skeleton';
import { ErrorState } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { meetingKeys, useNotes } from '../../hooks';
import { errorMessage, formatDateTime } from '../../lib/format';

const AUTOSAVE_MS = 1200;
type SaveState = 'idle' | 'dirty' | 'saving' | 'saved' | 'conflict' | 'error';

/** Shared rich-text notes for a meeting: autosave with a version check (Ticket 6). */
export function NotesEditor({ meetingId }: { meetingId: string }) {
  const notes = useNotes(meetingId);
  const qc = useQueryClient();
  // Bumped only when the user explicitly loads someone else's version; saves never remount.
  const [generation, setGeneration] = useState(0);
  const reload = async () => {
    await qc.refetchQueries({ queryKey: meetingKeys.notes(meetingId) });
    setGeneration((g) => g + 1);
  };
  if (notes.isPending) {
    return (
      <Card>
        <CardContent className="grid gap-2 pt-6">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-24 w-full" />
        </CardContent>
      </Card>
    );
  }
  if (notes.isError) return <ErrorState error={notes.error} onRetry={() => notes.refetch()} />;
  return <NotesEditorInner key={generation} meetingId={meetingId} initial={notes.data} onReload={reload} />;
}

function NotesEditorInner({ meetingId, initial, onReload }: { meetingId: string; initial: MeetingNotesDto; onReload: () => Promise<void> }) {
  const { client, currentUser } = useFacilitator();
  const version = useRef(initial.version);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const inFlight = useRef<Promise<void> | null>(null);
  const [state, setState] = useState<SaveState>('idle');
  const [savedAt, setSavedAt] = useState<string | null>(initial.updatedAt);
  const [error, setError] = useState<string | null>(null);

  const save = useCallback(
    async (editor: Editor) => {
      if (inFlight.current) await inFlight.current; // keep saves in order
      const run = (async () => {
        setState('saving');
        try {
          const res = await client.minutes.saveNotes(meetingId, { content: editor.getJSON() as TipTapDoc, version: version.current });
          version.current = res.version;
          setSavedAt(res.updatedAt);
          setState((s) => (s === 'saving' ? 'saved' : s));
        } catch (e) {
          if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') setState('conflict');
          else {
            setState('error');
            setError(errorMessage(e));
          }
        }
      })();
      inFlight.current = run;
      await run;
      inFlight.current = null;
    },
    [client, meetingId],
  );

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ heading: { levels: [2, 3] } }),
      Placeholder.configure({ placeholder: initial.canEdit ? 'Agenda, notes, anything worth remembering…' : 'No notes yet.' }),
    ],
    content: (initial.content as JSONContent | null) ?? '',
    editable: initial.canEdit,
    immediatelyRender: true,
    editorProps: {
      attributes: {
        class: cn(
          'min-h-40 px-3 py-2.5 text-sm leading-6 focus:outline-none',
          '[&_p]:my-1 [&_h2]:mt-3 [&_h2]:mb-1 [&_h2]:text-base [&_h2]:font-semibold [&_h3]:mt-2 [&_h3]:font-semibold',
          '[&_ul]:my-1 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground',
          '[&_p.is-editor-empty:first-child]:before:pointer-events-none [&_p.is-editor-empty:first-child]:before:float-left [&_p.is-editor-empty:first-child]:before:h-0 [&_p.is-editor-empty:first-child]:before:text-muted-foreground [&_p.is-editor-empty:first-child]:before:content-[attr(data-placeholder)]',
        ),
        'aria-label': 'Meeting notes',
        role: 'textbox',
        'aria-multiline': 'true',
      },
    },
    onUpdate: ({ editor: ed }) => {
      setState((s) => (s === 'conflict' ? s : 'dirty'));
      clearTimeout(timer.current);
      timer.current = setTimeout(() => void save(ed), AUTOSAVE_MS);
    },
  });

  // Flush pending edits when leaving the tab/page.
  useEffect(() => {
    return () => {
      clearTimeout(timer.current);
      if (editor && state === 'dirty') void save(editor);
    };
  }, [editor]);

  const loadLatest = async () => {
    const text = editor?.getText() ?? '';
    if (text) await navigator.clipboard?.writeText(text).catch(() => undefined);
    await onReload();
  };

  const tz = currentUser.timezone || 'UTC';
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle>Notes</CardTitle>
        <SaveIndicator state={state} savedAt={savedAt} tz={tz} by={initial.updatedBy?.name} error={error} />
      </CardHeader>
      <CardContent className="grid gap-3">
        {state === 'conflict' && (
          <div className="flex flex-wrap items-center gap-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="alert">
            <AlertTriangle className="size-4" />
            <span className="flex-1">Someone else edited these notes. Your latest text was copied to the clipboard when you load their version.</span>
            <Button size="sm" variant="outline" onClick={loadLatest}>
              <RefreshCw /> Load latest
            </Button>
          </div>
        )}
        {editor && initial.canEdit && <Toolbar editor={editor} />}
        <div className={cn('rounded-md border', initial.canEdit && 'focus-within:ring-2 focus-within:ring-ring/40')}>
          <EditorContent editor={editor} />
        </div>
      </CardContent>
    </Card>
  );
}

function SaveIndicator({ state, savedAt, tz, by, error }: { state: SaveState; savedAt: string | null; tz: string; by?: string; error: string | null }) {
  const base = 'inline-flex items-center gap-1.5 text-xs text-muted-foreground';
  if (state === 'saving') return <span className={base}><Loader2 className="size-3 animate-spin" /> Saving…</span>;
  if (state === 'dirty') return <span className={base}>Unsaved changes</span>;
  if (state === 'saved') return <span className={base} role="status"><Check className="size-3" /> Saved</span>;
  if (state === 'error') return <span className={cn(base, 'text-destructive')}>Not saved: {error}</span>;
  if (state === 'conflict') return <span className={cn(base, 'text-amber-700')}>Conflict</span>;
  return savedAt ? <span className={base}>Last edited {formatDateTime(savedAt, tz)}{by ? ` by ${by}` : ''}</span> : null;
}

function Toolbar({ editor }: { editor: Editor }) {
  const s = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive('bold'),
      italic: e.isActive('italic'),
      h2: e.isActive('heading', { level: 2 }),
      bullet: e.isActive('bulletList'),
      ordered: e.isActive('orderedList'),
    }),
  });
  const items = [
    { label: 'Bold', icon: Bold, active: s.bold, run: () => editor.chain().focus().toggleBold().run() },
    { label: 'Italic', icon: Italic, active: s.italic, run: () => editor.chain().focus().toggleItalic().run() },
    { label: 'Heading', icon: Heading2, active: s.h2, run: () => editor.chain().focus().toggleHeading({ level: 2 }).run() },
    { label: 'Bulleted list', icon: List, active: s.bullet, run: () => editor.chain().focus().toggleBulletList().run() },
    { label: 'Numbered list', icon: ListOrdered, active: s.ordered, run: () => editor.chain().focus().toggleOrderedList().run() },
  ];
  return (
    <div role="toolbar" aria-label="Formatting" className="flex flex-wrap gap-1">
      {items.map((i) => (
        <Button
          key={i.label}
          type="button"
          size="icon"
          variant={i.active ? 'secondary' : 'ghost'}
          className="size-8"
          aria-label={i.label}
          aria-pressed={i.active}
          onClick={i.run}
        >
          <i.icon className="size-4" />
        </Button>
      ))}
    </div>
  );
}
