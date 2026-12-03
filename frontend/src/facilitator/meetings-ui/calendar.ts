// Copied from the Facilitator repo (packages/meetings-ui/src/calendar.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/** Separate entry so FullCalendar is only bundled where the calendar is used: `@facilitator/meetings-ui/calendar`. */
export {
  MeetingCalendar,
  CALENDAR_VIEWS,
  DEFAULT_CALENDAR_STATE,
  STATUS_COLORS,
  type CalendarState,
  type CalendarView,
  type MeetingCalendarProps,
} from './components/MeetingCalendar';
export { MeetingPeekSheet } from './components/MeetingPeekSheet';
