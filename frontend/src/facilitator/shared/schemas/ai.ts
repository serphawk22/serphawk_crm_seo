// Copied from the Facilitator repo (packages/shared/src/schemas/ai.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import { DateOnlySchema, PrioritySchema } from './minutes';

/**
 * What the model must return (OpenAI Structured Outputs). Every field is required; "unknown"
 * is expressed as null, which is what strict JSON-schema mode expects.
 */
export const MeetingSummarySchema = z.object({
  summary: z.string().describe('A 5–8 sentence overview of the meeting for someone who missed it.'),
  keyDiscussionPoints: z.array(z.string()).describe('The main topics discussed, one short sentence each.'),
  decisions: z.array(z.object({ text: z.string() })).describe('Decisions that were actually agreed, not proposals.'),
  actionItems: z
    .array(
      z.object({
        title: z.string().describe('Imperative, specific: "Send revised pricing to Northwind".'),
        description: z.string().nullable(),
        ownerName: z.string().nullable().describe('The person responsible, exactly as named in the input, or null.'),
        dueDate: z.string().nullable().describe('YYYY-MM-DD when the input implies a date, else null.'),
        dueDateText: z.string().nullable().describe('The original phrase, e.g. "end of next week".'),
        priority: PrioritySchema.nullable(),
        evidence: z.string().describe('A short quote from the input that supports this item.'),
      }),
    )
    .describe('Follow-ups someone committed to. Do not invent any.'),
  openQuestions: z.array(z.string()),
  suggestedOutcome: z.string().nullable().describe("One of the organization's outcome keys, or null."),
});
export type MeetingSummary = z.infer<typeof MeetingSummarySchema>;

/** A summary as shown/edited in the app: action items carry the resolved assignee. */
export const SummaryActionItemSchema = z.object({
  title: z.string().trim().min(1).max(300),
  description: z.string().trim().max(5000).nullable(),
  ownerName: z.string().nullable(),
  assigneeUserId: CrmIdSchema.nullable(),
  /** 0–1; below ~0.75 the UI asks the user to confirm. */
  assigneeConfidence: z.number().min(0).max(1).nullable(),
  dueDate: DateOnlySchema.nullable(),
  dueDateText: z.string().nullable(),
  priority: PrioritySchema.nullable(),
  evidence: z.string(),
  /** Unticked items are not saved into the minutes. */
  include: z.boolean(),
});
export type SummaryActionItem = z.infer<typeof SummaryActionItemSchema>;

export const SummaryDraftSchema = z.object({
  summary: z.string().max(10_000),
  keyDiscussionPoints: z.array(z.string().trim().min(1).max(2000)).max(50),
  decisions: z.array(z.string().trim().min(1).max(2000)).max(50),
  actionItems: z.array(SummaryActionItemSchema).max(50),
  openQuestions: z.array(z.string().max(2000)).max(50),
  suggestedOutcome: z.string().nullable(),
});
export type SummaryDraft = z.infer<typeof SummaryDraftSchema>;

/** Below this many characters of real notes + transcript, there is nothing to summarize. */
export const MIN_SUMMARY_INPUT_CHARS = 30;

export const SUMMARY_SOURCES = ['NOTES', 'TRANSCRIPT'] as const;
export const SummarySourceSchema = z.enum(SUMMARY_SOURCES);
export type SummarySource = z.infer<typeof SummarySourceSchema>;

export const CreateSummaryInputSchema = z.object({
  sources: z.array(SummarySourceSchema).min(1).max(2),
  /** Which transcript to use (defaults to the latest). */
  transcriptId: z.uuid().optional(),
});
export type CreateSummaryInput = z.input<typeof CreateSummaryInputSchema>;

export const UpdateSummaryDraftInputSchema = z.object({ draft: SummaryDraftSchema });
export type UpdateSummaryDraftInput = z.input<typeof UpdateSummaryDraftInputSchema>;

export const SUMMARY_STATUSES = ['PENDING', 'PROCESSING', 'READY', 'FAILED'] as const;
export type SummaryStatus = (typeof SUMMARY_STATUSES)[number];

export interface AiSummaryDto {
  id: string;
  version: number;
  status: SummaryStatus;
  inputSources: SummarySource[];
  model: string | null;
  promptVersion: string;
  /** The edited draft if any, else the model output (both in draft shape). */
  draft: SummaryDraft | null;
  edited: boolean;
  isSaved: boolean;
  /** Started automatically (recording transcribed / meeting ended). */
  auto: boolean;
  /** Written into the notes and minutes automatically. */
  autoApplied: boolean;
  savedAt: string | null;
  savedBy: { id: string; name: string } | null;
  error: string | null;
  createdAt: string;
}

// ───────────── Transcripts & recordings ─────────────

export const TRANSCRIPT_SOURCES = ['RECORDING', 'PASTE', 'UPLOAD_TEXT'] as const;
export type TranscriptSource = (typeof TRANSCRIPT_SOURCES)[number];
export const MAX_TRANSCRIPT_CHARS = 1_000_000;

export const CreateTranscriptInputSchema = z.object({
  source: z.enum(['PASTE', 'UPLOAD_TEXT']),
  /** Raw text, or the contents of a .txt / .vtt / .srt file (normalized on the server). */
  text: z.string().min(1, 'The transcript is empty').max(MAX_TRANSCRIPT_CHARS),
  filename: z.string().max(255).optional(),
});
export type CreateTranscriptInput = z.input<typeof CreateTranscriptInputSchema>;

export const UpdateTranscriptInputSchema = z.object({ editedText: z.string().min(1).max(MAX_TRANSCRIPT_CHARS) });
export type UpdateTranscriptInput = z.input<typeof UpdateTranscriptInputSchema>;

export interface TranscriptDto {
  id: string;
  source: TranscriptSource;
  text: string;
  edited: boolean;
  recordingId: string | null;
  segments: { startSec: number; endSec: number; text: string }[] | null;
  language: string | null;
  createdAt: string;
}

export const RECORDING_MIME_TYPES = [
  'audio/mpeg',
  'audio/mp3',
  'audio/mp4',
  'audio/x-m4a',
  'audio/m4a',
  'audio/wav',
  'audio/x-wav',
  'audio/webm',
  'audio/ogg',
  'audio/flac',
  'video/mp4',
  'video/webm',
  'video/quicktime',
] as const;
export const MAX_RECORDING_BYTES = 500 * 1024 * 1024;

/** UPLOAD = a file, RECORDER = the in-app recorder, BOT = a meeting bot integration. */
export const RECORDING_SOURCES = ['UPLOAD', 'RECORDER', 'BOT'] as const;
export type RecordingSource = (typeof RECORDING_SOURCES)[number];

export const RecordingUploadInputSchema = z.object({
  filename: z.string().trim().min(1).max(255),
  mimeType: z.enum(RECORDING_MIME_TYPES, { message: 'Unsupported file type' }),
  sizeBytes: z
    .number()
    .int()
    .positive()
    .max(MAX_RECORDING_BYTES, `Recordings can be at most ${MAX_RECORDING_BYTES / 1024 / 1024} MB`),
  /** The uploader confirms everyone recorded agreed to it. */
  consent: z.literal(true, { message: 'Confirm that participants consented to recording' }),
  /** The bot source is set by the server only. */
  source: z.enum(['UPLOAD', 'RECORDER']).default('UPLOAD'),
  /** Recorder: how long the recording is (shown before transcription finishes). */
  durationSec: z.number().int().min(0).max(24 * 3600).optional(),
});
export type RecordingUploadInput = z.input<typeof RecordingUploadInputSchema>;

export const RECORDING_STATUSES = ['PENDING_UPLOAD', 'UPLOADED', 'PROCESSING', 'TRANSCRIBED', 'FAILED', 'EXPIRED'] as const;
export type RecordingStatus = (typeof RECORDING_STATUSES)[number];

export interface RecordingDto {
  id: string;
  filename: string;
  mimeType: string;
  sizeBytes: number;
  durationSec: number | null;
  status: RecordingStatus;
  source: RecordingSource;
  error: string | null;
  expiresAt: string;
  createdAt: string;
}

export interface RecordingUploadDto {
  recording: RecordingDto;
  /** PUT the file here with the given headers, then call confirm. */
  uploadUrl: string;
  headers: Record<string, string>;
}

export interface RecordingDownloadUrlDto {
  recordingId: string;
  downloadUrl: string;
  expiresInSec: number;
  filename: string;
  mimeType: string;
}

export const RECALL_BOT_STATUSES = ['STARTING', 'JOINING', 'RECORDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'CANCELLED'] as const;
export type RecallBotStatus = (typeof RECALL_BOT_STATUSES)[number];

export const RECALL_RECORDING_STATUSES = ['NONE', 'PROCESSING', 'DONE', 'FAILED'] as const;
export type RecallRecordingStatus = (typeof RECALL_RECORDING_STATUSES)[number];

export const RECALL_TRANSCRIPT_STATUSES = ['NONE', 'PROCESSING', 'DONE', 'FAILED', 'FALLBACK_OPENAI'] as const;
export type RecallTranscriptStatus = (typeof RECALL_TRANSCRIPT_STATUSES)[number];

export interface RecallBotDto {
  id: string;
  meetingId: string;
  recallBotId: string | null;
  status: RecallBotStatus;
  recordingStatus: RecallRecordingStatus;
  transcriptStatus: RecallTranscriptStatus;
  meetingUrl: string;
  recordingId: string | null;
  transcriptId: string | null;
  error: string | null;
  createdByUserId: number;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface LaunchRecallBotInput {
  meetingUrl?: string;
  botName?: string;
}

export interface RecallBotResponseDto {
  bot: RecallBotDto | null;
  alreadyActive?: boolean;
}

/** Everything the AI tab needs in one request. */
export interface AiOverviewDto {
  /** Org setting + server configuration. */
  enabled: boolean;
  configured: boolean;
  recordingEnabled: boolean;
  canGenerate: boolean;
  hasNotes: boolean;
  transcripts: TranscriptDto[];
  recordings: RecordingDto[];
  summaries: AiSummaryDto[];
  recallEnabled?: boolean;
  recallBot?: RecallBotDto | null;
}
