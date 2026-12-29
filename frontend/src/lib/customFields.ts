export type EntityKey = "leads" | "contacts" | "clients";
export type FieldType = "text" | "number" | "email" | "phone" | "date" | "select" | "textarea";

export interface CustomFieldDef {
  id: string;
  entity: EntityKey;
  label: string;
  key: string;
  type: FieldType;
  required: boolean;
}

export const CUSTOM_FIELDS_STORAGE_KEY = "serphawk_custom_field_defs_v1";
export const CUSTOM_FIELDS_UPDATED_EVENT = "serphawk-custom-fields-updated";

export function toFieldKey(label: string) {
  return label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export function loadCustomFieldDefs(entity?: EntityKey): CustomFieldDef[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(CUSTOM_FIELDS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return entity ? parsed.filter((f: CustomFieldDef) => f.entity === entity) : parsed;
  } catch {
    return [];
  }
}

export function saveCustomFieldDefs(defs: CustomFieldDef[]) {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(CUSTOM_FIELDS_STORAGE_KEY, JSON.stringify(defs));
    window.dispatchEvent(new CustomEvent(CUSTOM_FIELDS_UPDATED_EVENT));
  } catch {}
}

/**
 * Merges tenant-configured permanent custom fields with any existing custom_fields object
 * on a record so configured fields always appear in the form without losing ad-hoc values.
 */
export function mergeConfiguredFields(
  configured: CustomFieldDef[],
  existing?: Record<string, any> | null
): { key: string; value: string }[] {
  const safeExisting =
    existing && typeof existing === "object" && !Array.isArray(existing) ? existing : {};
  const result: { key: string; value: string }[] = [];
  const seen = new Set<string>();

  for (const def of configured) {
    const k = def.key || toFieldKey(def.label);
    if (!k) continue;
    seen.add(k);
    const val = safeExisting[k] ?? safeExisting[def.label] ?? "";
    result.push({ key: k, value: val === null || val === undefined ? "" : String(val) });
  }

  for (const [k, v] of Object.entries(safeExisting)) {
    if (seen.has(k) || k === "is_sample" || k === "business_name") continue;
    result.push({ key: k, value: v === null || v === undefined ? "" : String(v) });
  }

  return result;
}
