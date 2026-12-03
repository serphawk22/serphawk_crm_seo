# Facilitator inside the CRM

Facilitator (meeting management) runs here as real CRM pages under `/facilitator/*` (no iframe).
Its **backend is the CRM add-on `addons/facilitator`** (FastAPI, routes under `/facilitator/api/v1/...` on the CRM
backend). The browser reaches it through the CRM's own same-origin proxy: the SDK base is `/api/backend/facilitator`,
so requests are `/api/backend/facilitator/api/v1/...` (the proxy forwards the CRM session token and adds the
company-host signature). The old separate Facilitator service (`D:/CRM/facilitator`, port 5173) is no longer used.

**This CRM copy is the source of truth.** `scripts/sync-facilitator.mjs` must not be re-run (it would wipe these
folders and undo the CRM changes: proxy base URL, CRM id types, removed directory pages).

## Layout

| Path | What | Edited by hand? |
|---|---|---|
| `shared/` | Zod contracts and types (`packages/shared/src`) | no, synced |
| `sdk/` | typed API client (`packages/sdk/src`) | no, synced |
| `ui/` | shadcn primitives (`packages/ui/src`, portals patched, see below) | no, synced |
| `meetings-ui/` | meeting features (`packages/meetings-ui/src`; `calendar.ts` = FullCalendar entry) | no, synced |
| `app/` | Facilitator's screens: `views/`, `components/`, `hooks/`, `lib/format.ts`, `auth/guards.tsx` (`apps/next/src`) | no, synced |
| `crm/` | CRM adapters: `AuthProvider` (CRM session), `api` (client + base URL), `FacilitatorBridge` (router + `/facilitator` paths), `FacilitatorShell` (providers, `.fac-root`, portal root, toasts), `portal`, `branding` | **yes** |
| `styles/facilitator.css` | Tailwind v4 theme input (Facilitator's theme) | **yes** |
| `styles/shadcn-tailwind.css` | copy of `shadcn/dist/tailwind.css` | no, synced |
| `facilitator.generated.css` | built, scoped stylesheet imported by `src/app/facilitator/layout.tsx` | no, generated |

Pages: `src/app/facilitator/**` (thin wrappers around `app/views/*`; `layout.tsx` wraps them in `FacilitatorShell`).

## Re-syncing after Facilitator changes (historical — do NOT run any more)

```bash
node scripts/sync-facilitator.mjs [path-to-facilitator-repo]   # default ../../facilitator
npm run facilitator:css                                         # rebuild facilitator.generated.css
```

The sync script wipes and re-copies `shared/ sdk/ ui/ meetings-ui/ app/`, then:
- rewrites imports: `@facilitator/shared|sdk|meetings-ui[/calendar]|ui/...` → `@/facilitator/...`, the app's own `@/x` → `@/facilitator/app/x`,
  and `@/auth/AuthProvider`, `@/lib/api`, `@/features/FacilitatorBridge` → the adapters in `crm/`;
- `lucide-react` → `lucide-react-fac` (alias of lucide-react v1; the CRM keeps its own lucide-react 0.x);
- prefixes the app's internal links with `/facilitator` (`/` → `/facilitator/dashboard`); meetings-ui uses `paths` from `crm/FacilitatorBridge`;
- passes `container={getFacPortalContainer()}` to every Radix `*.Portal` in `ui/`;
- marks, per file, the lint rules the CRM's ESLint config adds on top of Facilitator's own (`/* eslint-disable … */` header).
It fails loudly when a patch no longer applies. Run `npx tsc --noEmit` and `npx eslint src/facilitator src/app/facilitator` afterwards.

## Styles

Facilitator's shadcn tokens (`--primary`, `--border`, `bg-card`, …) clash with the CRM's. `scripts/build-facilitator-css.mjs`
builds `styles/facilitator.css` with Tailwind v4 (scanning only `src/facilitator` and `src/app/facilitator`) and scopes every rule
under `.fac-root` (`:root/html/body` → `.fac-root`, keyframes prefixed `fac-`). CRM pages are unaffected even after a Facilitator page
loaded the stylesheet. Dark mode follows the CRM (`.dark` / `[data-theme="dark"]` on `<html>`).
Popups render into `<div class="fac-root" id="fac-portal-root">` at the end of `<body>` (rendered by `FacilitatorShell`).
Note: classes on a `.fac-root` element itself are not matched by the scoped utilities; put them on a child.

## Auth

The CRM session token (`localStorage.crm_token`) is the Bearer token (`api.auth.setCrmToken`); the CRM's global fetch
patch also adds it (plus `X-User-ID` / `X-Tenant-ID`) to every same-origin request, so the SDK sends relative URLs.
`GET /facilitator/api/v1/auth/me` decides: 401/no token → "Sign in" message linking to the CRM's `/login`;
403 (role without access, module `facilitator` switched off, no company) → "No access"; unreachable → retry.
Errors may be Facilitator's `{code, message, details?}` or the CRM's `{detail, feature?}`; `sdk/client.ts` (`toApiError`) handles both.
Mutations made while offline fail fast (the CRM's offline queue is not used for Facilitator).
There is no Facilitator login, password, invite or RSVP page in the CRM (RSVP links in emails point at the backend's
public page through the proxy).

## CRM records

People, companies and contacts are CRM records, shown read-only (there are no Facilitator Users/Teams/Companies/
Contacts pages). Ids are strings: users/contacts are integer ids (`"12"`), companies are `client:12` / `lead:5`
(`CrmIdSchema` in `shared/schemas/common.ts`); Facilitator's own rows keep UUIDs (`IdSchema`). Company links go to the
CRM's `/admin/clients/<id>` and `/leads/<id>` pages; contacts are plain text (the CRM has no contact detail page).

## Configuration

No Facilitator-specific frontend configuration: the base URL is the CRM's `API_BASE_URL` (`/api/backend`) + `/facilitator`.
