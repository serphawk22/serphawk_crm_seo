'use client';

import dynamic from 'next/dynamic';

// FullCalendar is the heaviest dependency; load it only when the calendar is opened (browser only).
const CalendarPage = dynamic(
  () => import('@/facilitator/app/views/meetings/CalendarPage').then((m) => m.CalendarPage),
  { ssr: false },
);

export default function Page() {
  return <CalendarPage />;
}
