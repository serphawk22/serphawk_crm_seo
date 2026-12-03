// Copied from the Facilitator repo (packages/meetings-ui/src/components/CustomerMeetings.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { CalendarPlus } from 'lucide-react-fac';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { useFacilitator } from '../provider';
import { MeetingList } from './MeetingList';

/**
 * Upcoming + past meetings for a CRM record. Drop into a contact or company page
 * (in the host CRM too). Full timeline with notes/tasks arrives in Ticket 9.
 */
export function CustomerMeetings({ companyId, contactId }: { companyId?: string; contactId?: string }) {
  const { can, navigate, paths } = useFacilitator();
  const filters = { companyId, contactId };
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>Meetings</CardTitle>
        {can('create', 'Meeting') && (
          <Button size="sm" variant="outline" onClick={() => navigate(paths.newMeeting(filters))}>
            <CalendarPlus /> Schedule
          </Button>
        )}
      </CardHeader>
      <CardContent className="grid gap-6">
        <section className="grid gap-2">
          <h3 className="text-sm font-medium text-muted-foreground">Upcoming</h3>
          <MeetingList compact filters={filters} defaultScope="upcoming" limit={5} hideCompanies={!!companyId} emptyText="Nothing scheduled" />
        </section>
        <section className="grid gap-2">
          <h3 className="text-sm font-medium text-muted-foreground">Past</h3>
          <MeetingList compact filters={filters} defaultScope="past" limit={5} hideCompanies={!!companyId} emptyText="No past meetings" />
        </section>
      </CardContent>
    </Card>
  );
}
