import type { CSSProperties } from 'react';
import type { Branding } from '@/facilitator/shared';

/**
 * Org branding as CSS variables for the `.fac-root` elements (never on <html>: the CRM has its own --primary).
 * Mirrors Facilitator's applyBranding().
 */
export function brandingStyle(branding: Branding | undefined): CSSProperties | undefined {
  if (!branding?.primaryColor) return undefined;
  return {
    '--primary': branding.primaryColor,
    '--ring': branding.primaryColor,
    '--primary-foreground': readableOn(branding.primaryColor),
  } as CSSProperties;
}

/** Black or white text, whichever contrasts better with the given hex color. */
function readableOn(hex: string): string {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return luminance > 0.4 ? '#0a0a0a' : '#ffffff';
}
