export const COMPANY_BASE_DOMAIN = "crm.serphawk.in";
export const COMPANY_DOMAINS_ENABLED = true;

const legacyBase = "serphawk.in";
const legacyPlatformHosts = new Set([legacyBase, `www.${legacyBase}`, `crm-seo.${legacyBase}`, `app.${legacyBase}`]);
const slugPattern = /^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$/;
const reserved = new Set("www api app mail smtp imap admin superadmin support static assets cdn status autodiscover".split(" "));

export function requestHostname(authority: string | null): string {
  return (authority?.toLowerCase().match(/^(\[[a-f0-9:]+\]|[a-z0-9.-]+)(?::[0-9]+)?$/)?.[1] || "");
}

export function localCrmHost(host: string): boolean {
  return ["localhost", "127.0.0.1", "[::1]"].includes(host) || /^[a-z0-9-]+\.localhost$/.test(host);
}

export function crmHostKind(host: string, allowLegacy = false): "platform" | "tenant" | null {
  if (host === COMPANY_BASE_DOMAIN || (allowLegacy && legacyPlatformHosts.has(host))) return "platform";
  for (const base of allowLegacy ? [COMPANY_BASE_DOMAIN, legacyBase] : [COMPANY_BASE_DOMAIN]) {
    const suffix = `.${base}`;
    if (!host.endsWith(suffix)) continue;
    const slug = host.slice(0, -suffix.length);
    if (slugPattern.test(slug) && !reserved.has(slug)) return "tenant";
  }
  return null;
}
