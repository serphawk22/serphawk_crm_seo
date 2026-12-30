"use client";

import { useEffect, useMemo, useState } from "react";
import { API_BASE_URL } from "@/config";
import {
  type CustomFieldDef,
  loadCustomFieldDefs,
} from "@/lib/customFields";
import EntityQuickForms from "./EntityQuickForms";

interface LeadSpace {
  id: number;
  name: string;
  stages?: { id?: number; name: string }[];
}

export default function CustomFieldsSettingsTab() {
  const [fields, setFields] = useState<CustomFieldDef[]>([]);
  const [spaces, setSpaces] = useState<LeadSpace[]>([]);

  useEffect(() => {
    setFields(loadCustomFieldDefs());
    fetch(`${API_BASE_URL}/lead-spaces`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        const list = Array.isArray(data?.spaces) ? data.spaces : Array.isArray(data) ? data : [];
        setSpaces(list);
      })
      .catch(() => {});
  }, []);

  const stageOptions = useMemo(() => {
    const first = spaces[0];
    if (first?.stages && first.stages.length > 0) {
      return first.stages.map((s) => s.name);
    }
    return ["New", "Contacted", "Neutral", "Positive", "Converted"];
  }, [spaces]);

  return (
    <div className="space-y-4">
      <EntityQuickForms
        customFields={{
          leads: fields.filter((f) => f.entity === "leads"),
          contacts: fields.filter((f) => f.entity === "contacts"),
          clients: fields.filter((f) => f.entity === "clients"),
        }}
        leadStatuses={stageOptions}
      />
    </div>
  );
}
