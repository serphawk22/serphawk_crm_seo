// Copied from the Facilitator repo (packages/sdk/src/index.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import type {
  AcceptInviteInput,
  ActivityDto,
  ActivityListQuery,
  ForgotPasswordInput,
  InviteUserInput,
  LoginInput,
  LoginResponse,
  MeResponse,
  OrganizationDto,
  OrgSettings,
  Paginated,
  ResetPasswordInput,
  TeamDto,
  UpdateOrganizationInput,
  UpdateOrgSettingsInput,
  UpdateUserInput,
  UpsertTeamInput,
  UserDto,
  UserListQuery,
  CompanyDto,
  CompanyInput,
  UpdateCompanyInput,
  ContactDto,
  ContactInput,
  UpdateContactInput,
  DirectoryListQuery,
  DirectorySearchResult,
  MeetingDto,
  MeetingListItemDto,
  MeetingListQuery,
  MeetingMutationResponse,
  CreateMeetingInput,
  UpdateMeetingInput,
  CompleteMeetingInput,
  CancelMeetingInput,
  ParticipantInput,
  ParticipantDto,
  CalendarQuery,
  CalendarResponse,
  DashboardDto,
  DashboardQuery,
  NotificationLogDto,
  NotificationPrefDto,
  PublicRsvpDto,
  RsvpResponse,
  UpdateNotificationPrefsInput,
  MeetingNotesDto,
  SaveNotesInput,
  MinutesDto,
  MinutesItemDto,
  MinutesItemType,
  CreateMinutesItemInput,
  ActionItemDto,
  CreateActionItemInput,
  UpdateActionItemInput,
  UpdateOutcomeInput,
  TaskDto,
  TaskListQuery,
  TaskSummaryDto,
  CreateTaskInput,
  UpdateTaskInput,
  ConvertActionItemInput,
  BulkConvertInput,
  AiOverviewDto,
  AiSummaryDto,
  CreateSummaryInput,
  SummaryDraft,
  TranscriptDto,
  CreateTranscriptInput,
  RecordingDto,
  RecordingDownloadUrlDto,
  RecordingUploadDto,
  RecordingUploadInput,
  RecallBotResponseDto,
  LaunchRecallBotInput,
  TimelineDto,
  TimelineQuery,
  ReportQuery,
  ReportSummaryDto,
  ReportTrendDto,
  ReportRowsDto,
  EmployeeRow,
  CustomerRow,
  FollowUpsReportDto,
  ReportName,
  ExportQueuedDto,
  LogoUploadDto,
  Branding,
  ApiKeyDto,
  ApiKeyCreatedDto,
  CreateApiKeyInput,
  WebhookEndpointDto,
  WebhookCreatedDto,
  WebhookDeliveryDto,
  CreateWebhookInput,
  UpdateWebhookInput,
  AuthConfigDto,
  CrmLoginInput,
  CrmLoginResponse,
} from '@/facilitator/shared';
import { HttpClient, type ClientOptions, type Query } from './client';

export { ApiError, HttpClient, type ClientOptions } from './client';

/** Typed client for the Facilitator API. Used by apps/web and (later) the host CRM. */
export function createFacilitatorClient(options: ClientOptions = {}) {
  const http = new HttpClient(options);
  const q = (o: object) => o as Query;

  return {
    http,

    auth: {
      async login(input: LoginInput) {
        const res = await http.request<LoginResponse>('POST', '/auth/login', { body: input, noRetry: true });
        http.setAccessToken(res.accessToken);
        return res;
      },
      async acceptInvite(input: AcceptInviteInput) {
        const res = await http.request<LoginResponse>('POST', '/auth/accept-invite', {
          body: input,
          noRetry: true,
        });
        http.setAccessToken(res.accessToken);
        return res;
      },
      async logout() {
        await http.request<void>('POST', '/auth/logout', { noRetry: true }).catch(() => undefined);
        http.setAccessToken(null);
      },
      refresh: () => http.refresh(),
      me: () => http.get<MeResponse>('/auth/me'),
      /** Public: which sign-in to show (`local` accounts or the host CRM's login). */
      config: () => http.public<AuthConfigDto>('GET', '/auth/config'),
      /** AUTH_MODE=crm: the CRM checks the credentials; its session token becomes the Bearer token. */
      async crmLogin(input: CrmLoginInput) {
        const res = await http.request<CrmLoginResponse>('POST', '/auth/crm-login', { body: input, noRetry: true });
        http.setRefreshEnabled(false);
        http.setAccessToken(res.token);
        return res;
      },
      /** AUTH_MODE=crm: use a CRM session token the host page already has (embedding, or a #crm_token= hand-off). */
      setCrmToken(token: string | null) {
        http.setRefreshEnabled(false);
        http.setAccessToken(token);
      },
      forgotPassword: (input: ForgotPasswordInput) => http.post<void>('/auth/forgot-password', input),
      resetPassword: (input: ResetPasswordInput) => http.post<void>('/auth/reset-password', input),
    },

    users: {
      list: (query: Partial<UserListQuery> = {}) => http.get<UserDto[]>('/users', q(query)),
      get: (id: string) => http.get<UserDto>(`/users/${id}`),
      invite: (input: InviteUserInput) => http.post<UserDto>('/users', input),
      update: (id: string, input: UpdateUserInput) => http.patch<UserDto>(`/users/${id}`, input),
      resendInvite: (id: string) => http.post<void>(`/users/${id}/resend-invite`),
    },

    teams: {
      list: () => http.get<TeamDto[]>('/teams'),
      create: (input: UpsertTeamInput) => http.post<TeamDto>('/teams', input),
      update: (id: string, input: UpsertTeamInput) => http.patch<TeamDto>(`/teams/${id}`, input),
      remove: (id: string) => http.delete<void>(`/teams/${id}`),
    },

    org: {
      get: () => http.get<OrganizationDto>('/org'),
      update: (input: UpdateOrganizationInput) => http.patch<OrganizationDto>('/org', input),
      getSettings: () => http.get<OrgSettings>('/org/settings'),
      updateSettings: (input: UpdateOrgSettingsInput) => http.patch<OrgSettings>('/org/settings', input),
      brandingPreview: (branding: Partial<Branding>) => http.post<{ subject: string; html: string }>('/org/branding/preview', { branding }),
      /** Upload a logo straight to storage; resolves to the URL to save in branding.logoUrl. */
      async uploadLogo(file: File): Promise<string> {
        const up = await http.post<LogoUploadDto>('/org/branding/logo-upload-url', { mimeType: file.type, sizeBytes: file.size });
        const res = await fetch(up.uploadUrl, { method: 'PUT', headers: up.headers, body: file });
        if (!res.ok) throw new Error(`Logo upload failed (${res.status})`);
        return up.logoUrl;
      },
    },

    companies: {
      list: (query: DirectoryListQuery = {}) => http.get<Paginated<CompanyDto>>('/companies', q(query)),
      get: (id: string) => http.get<CompanyDto>(`/companies/${id}`),
      create: (input: CompanyInput) => http.post<CompanyDto>('/companies', input),
      update: (id: string, input: UpdateCompanyInput) => http.patch<CompanyDto>(`/companies/${id}`, input),
      remove: (id: string) => http.delete<void>(`/companies/${id}`),
    },

    contacts: {
      list: (query: DirectoryListQuery = {}) => http.get<Paginated<ContactDto>>('/contacts', q(query)),
      get: (id: string) => http.get<ContactDto>(`/contacts/${id}`),
      create: (input: ContactInput) => http.post<ContactDto>('/contacts', input),
      update: (id: string, input: UpdateContactInput) => http.patch<ContactDto>(`/contacts/${id}`, input),
      remove: (id: string) => http.delete<void>(`/contacts/${id}`),
    },

    directory: {
      search: (text: string, types?: ('users' | 'contacts' | 'companies')[], limit?: number) =>
        http.get<DirectorySearchResult>('/directory/search', { q: text, types: types?.join(','), limit }),
    },

    meetings: {
      list: (query: MeetingListQuery = {}) => http.get<Paginated<MeetingListItemDto>>('/meetings', q(query)),
      calendar: (query: CalendarQuery, signal?: AbortSignal) =>
        http.get<CalendarResponse>('/meetings/calendar', q(query), signal),
      get: (id: string) => http.get<MeetingDto>(`/meetings/${id}`),
      create: (input: CreateMeetingInput) => http.post<MeetingMutationResponse>('/meetings', input),
      update: (id: string, input: UpdateMeetingInput) => http.patch<MeetingMutationResponse>(`/meetings/${id}`, input),
      remove: (id: string) => http.delete<void>(`/meetings/${id}`),
      complete: (id: string, input: CompleteMeetingInput) => http.post<MeetingDto>(`/meetings/${id}/complete`, input),
      cancel: (id: string, input: CancelMeetingInput) => http.post<MeetingDto>(`/meetings/${id}/cancel`, input),
      reinstate: (id: string, version: number) => http.post<MeetingDto>(`/meetings/${id}/reinstate`, { version }),
      participants: (id: string) => http.get<ParticipantDto[]>(`/meetings/${id}/participants`),
      addParticipant: (id: string, input: ParticipantInput) => http.post<MeetingDto>(`/meetings/${id}/participants`, input),
      removeParticipant: (id: string, participantId: string) =>
        http.delete<MeetingDto>(`/meetings/${id}/participants/${participantId}`),
      resendInvite: (id: string, participantId: string) =>
        http.post<{ queued: boolean }>(`/meetings/${id}/participants/${participantId}/resend-invite`),
      /** The signed-in user's own RSVP. */
      rsvp: (id: string, response: RsvpResponse) => http.post<MeetingDto>(`/meetings/${id}/rsvp`, { response }),
      notifications: (id: string) => http.get<NotificationLogDto[]>(`/meetings/${id}/notifications`),
      downloadIcs: (id: string) => http.download(`/meetings/${id}/ics`),
      updateOutcome: (id: string, input: UpdateOutcomeInput) => http.patch<MeetingDto>(`/meetings/${id}/outcome`, input),
    },

    /** Notes & minutes of a meeting (Ticket 6). */
    minutes: {
      notes: (meetingId: string) => http.get<MeetingNotesDto>(`/meetings/${meetingId}/notes`),
      saveNotes: (meetingId: string, input: SaveNotesInput) => http.put<MeetingNotesDto>(`/meetings/${meetingId}/notes`, input),
      get: (meetingId: string) => http.get<MinutesDto>(`/meetings/${meetingId}/minutes`),
      addItem: (meetingId: string, input: CreateMinutesItemInput) => http.post<MinutesItemDto>(`/meetings/${meetingId}/minutes-items`, input),
      updateItem: (meetingId: string, itemId: string, text: string) =>
        http.patch<MinutesItemDto>(`/meetings/${meetingId}/minutes-items/${itemId}`, { text }),
      removeItem: (meetingId: string, itemId: string) => http.delete<void>(`/meetings/${meetingId}/minutes-items/${itemId}`),
      reorderItems: (meetingId: string, type: MinutesItemType, ids: string[]) =>
        http.put<MinutesItemDto[]>(`/meetings/${meetingId}/minutes-items/order`, { type, ids }),
      addAction: (meetingId: string, input: CreateActionItemInput) => http.post<ActionItemDto>(`/meetings/${meetingId}/action-items`, input),
      updateAction: (meetingId: string, itemId: string, input: UpdateActionItemInput) =>
        http.patch<ActionItemDto>(`/meetings/${meetingId}/action-items/${itemId}`, input),
      removeAction: (meetingId: string, itemId: string) => http.delete<void>(`/meetings/${meetingId}/action-items/${itemId}`),
      reorderActions: (meetingId: string, ids: string[]) => http.put<ActionItemDto[]>(`/meetings/${meetingId}/action-items/order`, { ids }),
      convert: (meetingId: string, itemId: string, input: ConvertActionItemInput = {}) =>
        http.post<TaskDto>(`/meetings/${meetingId}/action-items/${itemId}/convert`, input),
      bulkConvert: (meetingId: string, input: BulkConvertInput) =>
        http.post<{ created: TaskDto[]; skipped: string[] }>(`/meetings/${meetingId}/action-items/convert`, input),
    },

    /** AI summaries, transcripts and recordings (Ticket 7). */
    ai: {
      overview: (meetingId: string) => http.get<AiOverviewDto>(`/meetings/${meetingId}/ai`),
      requestSummary: (meetingId: string, input: CreateSummaryInput) => http.post<AiSummaryDto>(`/meetings/${meetingId}/ai/summaries`, input),
      summary: (meetingId: string, summaryId: string) => http.get<AiSummaryDto>(`/meetings/${meetingId}/ai/summaries/${summaryId}`),
      updateDraft: (meetingId: string, summaryId: string, draft: SummaryDraft) =>
        http.patch<AiSummaryDto>(`/meetings/${meetingId}/ai/summaries/${summaryId}`, { draft }),
      saveIntoMinutes: (meetingId: string, summaryId: string) => http.post<AiSummaryDto>(`/meetings/${meetingId}/ai/summaries/${summaryId}/save`),
      addTranscript: (meetingId: string, input: CreateTranscriptInput) => http.post<TranscriptDto>(`/meetings/${meetingId}/ai/transcripts`, input),
      editTranscript: (meetingId: string, transcriptId: string, editedText: string) =>
        http.patch<TranscriptDto>(`/meetings/${meetingId}/ai/transcripts/${transcriptId}`, { editedText }),
      deleteTranscript: (meetingId: string, transcriptId: string) =>
        http.delete<{ deleted: boolean; id: string }>(`/meetings/${meetingId}/ai/transcripts/${transcriptId}`),
      /**
       * Full recording upload: presigned URL → direct PUT to storage (with progress) → confirm.
       * Browser only (uses XMLHttpRequest for upload progress).
       */
      /** Presigned upload + confirm. `source: 'RECORDER'` for the in-app recorder (with its duration). */
      async uploadRecording(
        meetingId: string,
        file: File,
        onProgress?: (fraction: number) => void,
        opts: { source?: 'UPLOAD' | 'RECORDER'; durationSec?: number } = {},
      ): Promise<RecordingDto> {
        const mimeType = (file.type.split(';')[0]?.trim() || 'audio/mpeg') as RecordingUploadInput['mimeType'];
        const input: RecordingUploadInput = { filename: file.name, mimeType, sizeBytes: file.size, consent: true, source: opts.source ?? 'UPLOAD', durationSec: opts.durationSec };
        const up = await http.post<RecordingUploadDto>(`/meetings/${meetingId}/ai/recordings/upload-url`, input);
        await new Promise<void>((resolve, reject) => {
          const xhr = new XMLHttpRequest();
          xhr.open('PUT', up.uploadUrl);
          for (const [k, v] of Object.entries(up.headers)) xhr.setRequestHeader(k, v);
          xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
          xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(`Upload failed (${xhr.status})`)));
          xhr.onerror = () => reject(new Error('Upload failed: storage not reachable'));
          xhr.send(file);
        });
        return http.post<RecordingDto>(`/meetings/${meetingId}/ai/recordings/${up.recording.id}/confirm`);
      },
      /** Short-lived (5-min) signed URL for secure recording playback/download. */
      getRecordingDownloadUrl: (meetingId: string, recordingId: string) =>
        http.get<RecordingDownloadUrlDto>(`/meetings/${meetingId}/ai/recordings/${recordingId}/download-url`),
      /** Optional Recall.ai meeting bot controls (available only when facilitator_recall is enabled). */
      getBot: (meetingId: string) => http.get<RecallBotResponseDto>(`/meetings/${meetingId}/ai/bot`),
      launchBot: (meetingId: string, input: LaunchRecallBotInput = {}) =>
        http.post<RecallBotResponseDto>(`/meetings/${meetingId}/ai/bot`, input),
      cancelBot: (meetingId: string) => http.post<RecallBotResponseDto>(`/meetings/${meetingId}/ai/bot/cancel`),
    },

    /** Meeting history for a CRM record (Ticket 9). */
    customers: {
      companyTimeline: (id: string, query: TimelineQuery = {}) => http.get<TimelineDto>(`/companies/${id}/timeline`, q(query)),
      contactTimeline: (id: string, query: TimelineQuery = {}) => http.get<TimelineDto>(`/contacts/${id}/timeline`, q(query)),
    },

    /** Analytics (Ticket 10). */
    reports: {
      summary: (query: ReportQuery) => http.get<ReportSummaryDto>('/reports/summary', q(query)),
      trend: (query: ReportQuery) => http.get<ReportTrendDto>('/reports/trend', q(query)),
      byEmployee: (query: ReportQuery) => http.get<ReportRowsDto<EmployeeRow>>('/reports/by-employee', q(query)),
      byCustomer: (query: ReportQuery) => http.get<ReportRowsDto<CustomerRow>>('/reports/by-customer', q(query)),
      followUps: (query: ReportQuery) => http.get<FollowUpsReportDto>('/reports/follow-ups', q(query)),
      /** File download, or `{ queued }` when the export is large and will be emailed. */
      async export(name: ReportName, query: ReportQuery, format: 'csv' | 'xlsx'): Promise<{ blob: Blob; filename: string | null } | ExportQueuedDto> {
        const params = new URLSearchParams(Object.entries({ ...query, format }).filter((e): e is [string, string] => typeof e[1] === 'string'));
        const res = await http.download(`/reports/${name}/export?${params}`);
        if (res.blob.type.includes('application/json')) return JSON.parse(await res.blob.text()) as ExportQueuedDto;
        return res;
      },
    },

    /** Host-CRM integration (admin): API keys and webhooks. */
    apiKeys: {
      list: () => http.get<ApiKeyDto[]>('/api-keys'),
      create: (input: CreateApiKeyInput) => http.post<ApiKeyCreatedDto>('/api-keys', input),
      revoke: (id: string) => http.delete<void>(`/api-keys/${id}`),
    },
    webhooks: {
      list: () => http.get<WebhookEndpointDto[]>('/webhooks'),
      create: (input: CreateWebhookInput) => http.post<WebhookCreatedDto>('/webhooks', input),
      update: (id: string, input: UpdateWebhookInput) => http.patch<WebhookEndpointDto>(`/webhooks/${id}`, input),
      remove: (id: string) => http.delete<void>(`/webhooks/${id}`),
      rotateSecret: (id: string) => http.post<WebhookCreatedDto>(`/webhooks/${id}/rotate-secret`),
      test: (id: string) => http.post<{ deliveryId: string }>(`/webhooks/${id}/test`),
      deliveries: (id: string) => http.get<WebhookDeliveryDto[]>(`/webhooks/${id}/deliveries`),
      retry: (deliveryId: string) => http.post<{ queued: boolean }>(`/webhooks/deliveries/${deliveryId}/retry`),
    },

    /** Follow-up tasks (Ticket 8). */
    tasks: {
      list: (query: TaskListQuery = {}) => http.get<Paginated<TaskDto>>('/tasks', q(query)),
      summary: () => http.get<TaskSummaryDto>('/tasks/summary'),
      get: (id: string) => http.get<TaskDto>(`/tasks/${id}`),
      create: (input: CreateTaskInput) => http.post<TaskDto>('/tasks', input),
      update: (id: string, input: UpdateTaskInput) => http.patch<TaskDto>(`/tasks/${id}`, input),
      remove: (id: string) => http.delete<void>(`/tasks/${id}`),
    },

    me: {
      notificationPrefs: () => http.get<NotificationPrefDto[]>('/me/notification-preferences'),
      updateNotificationPrefs: (input: UpdateNotificationPrefsInput) =>
        http.put<NotificationPrefDto[]>('/me/notification-preferences', input),
    },

    /** No-login endpoints used by public pages (RSVP links in emails). */
    public: {
      rsvp: (token: string) => http.public<PublicRsvpDto>('GET', `/public/rsvp/${encodeURIComponent(token)}`),
      respond: (token: string, response: RsvpResponse) =>
        http.public<PublicRsvpDto>('POST', `/public/rsvp/${encodeURIComponent(token)}`, { response }),
    },

    dashboard: {
      get: (query: DashboardQuery = {}) => http.get<DashboardDto>('/dashboard', q(query)),
    },

    activity: {
      list: (query: Partial<ActivityListQuery> = {}) =>
        http.get<Paginated<ActivityDto>>('/activity', q(query)),
    },
  };
}

export type FacilitatorClient = ReturnType<typeof createFacilitatorClient>;
