'use client';

import { RequirePermission } from '@/facilitator/app/auth/guards';
import { SettingsPage } from '@/facilitator/app/views/admin/SettingsPage';

export default function Page() {
  return (
    <RequirePermission action="update" subject="OrgSettings">
      <SettingsPage />
    </RequirePermission>
  );
}
