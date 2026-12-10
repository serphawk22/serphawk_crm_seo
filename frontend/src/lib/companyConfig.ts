export const COMPANY_BASE_DOMAIN = "crm.serphawk.in";
export const COMPANY_DOMAINS_ENABLED = true;

const slugPattern = /^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$/;
const reserved = new Set("www api app mail smtp imap admin superadmin support static assets cdn status autodiscover".split(" "));

export function requestHostname(authority: string | null): string {
  return (authority?.toLowerCase().match(/^(\[[a-f0-9:]+\]|[a-z0-9.-]+)(?::[0-9]+)?$/)?.[1] || "");
}

export function localCrmHost(host: string): boolean {
  return ["localhost", "127.0.0.1", "[::1]"].includes(host) || /^[a-z0-9-]+\.localhost$/.test(host);
}

export function crmHostKind(host: string): "platform" | "tenant" | null {
  if (host === COMPANY_BASE_DOMAIN) return "platform";
  const suffix = `.${COMPANY_BASE_DOMAIN}`;
  if (!host.endsWith(suffix)) return null;
  const slug = host.slice(0, -suffix.length);
  return slugPattern.test(slug) && !reserved.has(slug) ? "tenant" : null;
}
