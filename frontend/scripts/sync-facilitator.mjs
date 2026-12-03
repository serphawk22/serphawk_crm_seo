#!/usr/bin/env node
// ============================================================================================================
// DO NOT RE-RUN THIS SCRIPT.
// The CRM copy in src/facilitator (and src/app/facilitator) is now the source of truth: it was rewired to the
// Python Facilitator backend inside the CRM (addons/facilitator, SDK base /api/backend/facilitator), its Zod
// schemas accept CRM ids, and the Facilitator Companies/Contacts/Users/Teams pages were removed. Running this
// script would wipe src/facilitator/{shared,sdk,ui,meetings-ui,app} and undo all of that. Kept for history only.
// ============================================================================================================
if (!process.env.FACILITATOR_SYNC_I_KNOW_IT_OVERWRITES_THE_CRM_COPY) {
  console.error('sync-facilitator.mjs is retired: the CRM copy in src/facilitator is the source of truth. Not running.');
  process.exit(1);
}
/**
 * Copies the Facilitator frontend source into src/facilitator so its pages run as real CRM pages.
 *
 *   node scripts/sync-facilitator.mjs [path-to-facilitator-repo]   (default: ../../facilitator)
 *   npm run facilitator:css                                         (then rebuild the scoped stylesheet)
 *
 * What it does (see src/facilitator/README.md):
 *  - copies packages/shared, sdk, ui, meetings-ui and the needed parts of apps/next/src into
 *    src/facilitator/{shared,sdk,ui,meetings-ui,app} (wiping those folders first);
 *  - rewrites imports to the CRM's `@/` alias, `lucide-react` to `lucide-react-fac` (Facilitator needs v1;
 *    the CRM keeps its own lucide-react), and the app's auth/api/bridge to the CRM adapters in src/facilitator/crm;
 *  - prefixes the app's internal links with /facilitator ("/" becomes /facilitator/dashboard);
 *  - makes every Radix portal render into the `.fac-root` portal container so popups stay styled.
 * Hand-written files (src/facilitator/crm, styles/facilitator.css, README.md) are never touched.
 * Every patch is checked: if the Facilitator source changed so a patch no longer applies, the script fails.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const frontend = path.resolve(here, '..');
const src = path.resolve(process.argv[2] ?? process.env.FACILITATOR_DIR ?? path.join(frontend, '..', '..', 'facilitator'));
const dest = path.join(frontend, 'src', 'facilitator');

if (!fs.existsSync(path.join(src, 'packages', 'meetings-ui'))) {
  console.error(`Facilitator repo not found at ${src}`);
  process.exit(1);
}

/** [source dir (relative to the Facilitator repo), target dir (relative to src/facilitator), file filter]. */
const APP_FILES = [
  'views/HomePages.tsx',
  'views/meetings/',
  'views/tasks/',
  'views/reports/',
  'views/directory/',
  'views/admin/',
  'components/field.tsx',
  'components/states.tsx',
  'hooks/',
  'lib/format.ts',
  'auth/guards.tsx',
];
const COPIES = [
  { from: 'packages/shared/src', to: 'shared', keep: (f) => !f.endsWith('.spec.ts') },
  { from: 'packages/sdk/src', to: 'sdk', keep: () => true },
  // sonner.tsx (next-themes Toaster wrapper) is unused: the layout renders sonner's Toaster directly.
  { from: 'packages/ui/src', to: 'ui', keep: (f) => f !== 'components/sonner.tsx' },
  // styles.css / styles-entry.ts are the library build's stylesheet; the CRM builds its own (styles/facilitator.css).
  { from: 'packages/meetings-ui/src', to: 'meetings-ui', keep: (f) => f !== 'styles.css' && f !== 'styles-entry.ts' },
  {
    from: 'apps/next/src',
    to: 'app',
    keep: (f) => APP_FILES.some((p) => (p.endsWith('/') ? f.startsWith(p) : f === p)),
  },
];

/** The Facilitator app's own modules that the CRM replaces with adapters (src/facilitator/crm). */
const APP_REDIRECTS = {
  '@/auth/AuthProvider': '@/facilitator/crm/AuthProvider',
  '@/lib/api': '@/facilitator/crm/api',
  '@/features/FacilitatorBridge': '@/facilitator/crm/FacilitatorBridge',
  '@/lib/branding': '@/facilitator/crm/branding',
};

/** Facilitator page paths that live under /facilitator in the CRM. */
const APP_ROUTES = 'meetings|tasks|calendar|companies|contacts|admin|profile|reports';

function walk(dir, base = dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    return e.isDirectory() ? walk(full, base) : [path.relative(base, full).split(path.sep).join('/')];
  });
}

function rewriteSpecifier(spec, area, file) {
  if (spec === '@facilitator/shared') return '@/facilitator/shared';
  if (spec === '@facilitator/sdk') return '@/facilitator/sdk';
  if (spec === '@facilitator/meetings-ui') return '@/facilitator/meetings-ui';
  if (spec === '@facilitator/meetings-ui/calendar') return '@/facilitator/meetings-ui/calendar';
  if (spec.startsWith('@facilitator/ui/')) return '@/facilitator/ui/' + spec.slice('@facilitator/ui/'.length);
  if (spec.startsWith('@facilitator/')) throw new Error(`${file}: unmapped import ${spec}`);
  if (spec === 'lucide-react' || spec.startsWith('lucide-react/')) return spec.replace(/^lucide-react/, 'lucide-react-fac');
  if (area === 'app') {
    if (APP_REDIRECTS[spec]) return APP_REDIRECTS[spec];
    if (file === 'auth/guards.tsx' && spec === './AuthProvider') return APP_REDIRECTS['@/auth/AuthProvider'];
    if (spec.startsWith('@/')) return '@/facilitator/app/' + spec.slice(2);
  }
  // Relative ESM imports written with .js (sdk): the CRM resolves the .ts source.
  if (spec.startsWith('.') && spec.endsWith('.js')) return spec.slice(0, -3);
  return spec;
}

let patchCount = 0;
function patch(text, file, re, replacement, { min = 1 } = {}) {
  let n = 0;
  const out = text.replace(re, (...args) => {
    n++;
    return typeof replacement === 'function' ? replacement(...args) : replacement.replace(/\$(\d)/g, (_, i) => args[Number(i)] ?? '');
  });
  if (n < min) throw new Error(`${file}: patch ${re} matched ${n} time(s), expected at least ${min}. Update scripts/sync-facilitator.mjs.`);
  patchCount += n;
  return out;
}

function transform(text, area, file) {
  // Import / export / dynamic-import specifiers.
  text = text.replace(
    /(\bfrom\s+|\bimport\s*\(\s*|\bimport\s+)(['"])([^'"\n]+)\2/g,
    (m, lead, q, spec) => `${lead}${q}${rewriteSpecifier(spec, area, file)}${q}`,
  );

  if (area === 'app') {
    // Internal links: '/meetings/…', `/companies/${id}`, "/tasks?task=…" → under /facilitator.
    text = text.replace(new RegExp(`(['"\`])/(${APP_ROUTES})(?=[/?'"\`$])`, 'g'), '$1/facilitator/$2');
    // The dashboard ("/") in links and navigation.
    text = text.replace(/(\bhref=|\bto=|\.push\(|\.replace\()(['"])\/\2/g, '$1$2/facilitator/dashboard$2');
  }

  if (area === 'ui' && /Primitive\.Portal\b/.test(text)) {
    text = patch(text, file, /<(\w+)Primitive\.Portal\b/g, '<$1Primitive.Portal container={getFacPortalContainer()}');
    text = patch(text, file, /^((?:'use client'|"use client");?\s*\n)?/, (m) => `${m}\nimport { getFacPortalContainer } from "@/facilitator/crm/portal"\n`);
  }
  return text;
}

const header = (rel) => `// Copied from the Facilitator repo (${rel}) by scripts/sync-facilitator.mjs. Do not edit here: change the source and re-run the script.\n`;

let fileCount = 0;
for (const { from, to, keep } of COPIES) {
  const srcDir = path.join(src, from);
  const outDir = path.join(dest, to);
  fs.rmSync(outDir, { recursive: true, force: true });
  for (const rel of walk(srcDir).filter(keep)) {
    const input = fs.readFileSync(path.join(srcDir, rel), 'utf8');
    const isCode = /\.(ts|tsx)$/.test(rel);
    let output = isCode ? transform(input, to, rel) : input;
    if (isCode) {
      // Keep a leading 'use client' directive first in the file.
      const m = /^(['"]use client['"];?\s*\n)/.exec(output);
      output = m ? m[1] + header(`${from}/${rel}`) + output.slice(m[1].length) : header(`${from}/${rel}`) + output;
    }
    const target = path.join(outDir, rel);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, output);
    fileCount++;
  }
}

// shadcn's Tailwind helpers (custom variants, accordion/scroll-fade utilities), imported by styles/facilitator.css.
const shadcnCss = [
  path.join(src, 'apps/next/node_modules/shadcn/dist/tailwind.css'),
  path.join(src, 'packages/meetings-ui/node_modules/shadcn/dist/tailwind.css'),
].find((p) => fs.existsSync(p));
if (!shadcnCss) throw new Error('shadcn/dist/tailwind.css not found in the Facilitator repo (run pnpm install there).');
fs.mkdirSync(path.join(dest, 'styles'), { recursive: true });
fs.writeFileSync(
  path.join(dest, 'styles', 'shadcn-tailwind.css'),
  `/* Copied from shadcn/dist/tailwind.css (MIT) by scripts/sync-facilitator.mjs. */\n` + fs.readFileSync(shadcnCss, 'utf8'),
);

// Audit: no import may still point at the monorepo packages or the CRM's lucide-react.
const leftovers = walk(dest)
  .filter((f) => /\.(ts|tsx)$/.test(f) && !f.startsWith('crm/'))
  .flatMap((f) => {
    const t = fs.readFileSync(path.join(dest, f), 'utf8');
    return /from\s+['"](@facilitator\/|lucide-react['"/])/.test(t) ? [f] : [];
  });
if (leftovers.length) throw new Error(`Unrewritten imports in: ${leftovers.join(', ')}`);

// The copied code is linted in the Facilitator repo under its own ESLint config. The CRM's config adds rules
// (Next.js core-web-vitals, React Compiler checks) that flag some of it; rather than changing the code or the
// CRM config, mark exactly those rules per file, so `eslint src/facilitator` is clean and anything new still shows.
const { ESLint } = await import('eslint');
const eslint = new ESLint({ cwd: frontend });
const copiedDirs = COPIES.map((c) => path.join(dest, c.to));
const results = await eslint.lintFiles(copiedDirs);
let annotated = 0;
for (const r of results) {
  const rules = [...new Set(r.messages.map((m) => m.ruleId).filter(Boolean))].sort();
  if (r.messages.some((m) => !m.ruleId)) throw new Error(`${r.filePath}: ${r.messages.find((m) => !m.ruleId).message}`);
  if (!rules.length) continue;
  const text = fs.readFileSync(r.filePath, 'utf8');
  fs.writeFileSync(r.filePath, `/* eslint-disable ${rules.join(', ')} -- copied Facilitator code, linted in its own repo */\n${text}`);
  annotated++;
}

console.log(
  `Synced ${fileCount} files from ${src} into src/facilitator (${patchCount} portal patches, ${annotated} files with CRM-only lint rules marked). Now run: npm run facilitator:css`,
);
