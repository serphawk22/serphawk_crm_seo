/**
 * Radix popups (dialogs, menus, popovers, selects, tooltips, sheets) render into a portal. In the CRM that
 * portal must sit inside a `.fac-root` element, because every Facilitator style is scoped under `.fac-root`.
 * The Facilitator layout renders `<div class="fac-root" id="fac-portal-root">` at the end of <body>;
 * the copied ui components pass this as the portal `container` (null → Radix falls back to document.body).
 */
export const FAC_PORTAL_ROOT_ID = 'fac-portal-root';

export function getFacPortalContainer(): HTMLElement | null {
  if (typeof document === 'undefined') return null;
  return document.getElementById(FAC_PORTAL_ROOT_ID);
}
