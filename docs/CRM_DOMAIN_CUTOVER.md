# CRM domain cutover

The shared CRM platform uses `https://crm.serphawk.in`. Each active reservation in `tenant_domains` uses `https://<slug>.crm.serphawk.in`. Approach uses `https://approach.crm.serphawk.in`. The cutover reuses the existing CRM Vercel project, Railway backend, and database.

## Prepare

1. Record the current Vercel and Railway deployments and Vercel domain bindings. Keep the MilesWeb registration and Vercel nameservers. Preserve explicit infrastructure, email, and verification records.
2. On the CRM Vercel project verify `crm.serphawk.in` and add `*.crm.serphawk.in`. Wait for Vercel to issue TLS for the nested wildcard. Check HTTPS on Approach and a previously unused name. Check the exact `dapros.crm.serphawk.in` binding separately if it will be used after the owner releases it from its prior project.
3. In the existing Google OAuth client, add JavaScript origin `https://crm.serphawk.in` and callback `https://crm.serphawk.in/api/backend/auth/google/callback`. Keep existing callback registrations during the overlap. Confirm the CRM Turnstile widget authorizes `crm.serphawk.in` and its children.
4. Confirm Approach already has an active `approach` slug in CRM Client Management. Check the other active reservations and any exact Vercel bindings that would take precedence over the wildcard.

## Switch

1. Set `CRM_ALLOW_LEGACY_HOSTS=1` on the CRM Vercel project's production environment. The compatibility release defaults to overlap on Railway. The backend uses `https://crm.serphawk.in` when `FRONTEND_URL` still names a retired platform host. Keep the signing secret and existing production credentials unchanged.
2. Deploy through the connected GitHub production branch. Verify that both Railway and Vercel deployed the same commit. Check SuperAdmin login on `crm.serphawk.in`, company branding and tenant login on active nested hosts, and company isolation. Verify Google sign-in and published lead forms where configured. Unknown slugs should show Company Unavailable.
3. `serphawk.in` and `www.serphawk.in` already serve the public website. Keep `*.serphawk.in` attached to the CRM until active tenants have working nested URLs. For a nested hostname assigned to a separate project, wait for the owner to release that exact binding and verify the shared workspace before retiring its old URL. Then remove the old wildcard from the CRM project, remove `CRM_ALLOW_LEGACY_HOSTS` from Vercel, and set it to `0` on Railway or remove overlap support in the next backend release. Old and new browser origins require separate sign-ins.
4. Check continued delivery on the backend's existing webhook host, CRM HTTPS and sign-in, and public website HTTPS and legal pages. Restore the previous CRM deployments and wildcard assignment if these checks regress.

For signed routing verification, run `node scripts/check-company-proxy-redirect.mjs` and `node scripts/check-auth-navigation.mjs` from `frontend`, then run `tests.test_lead_capture` and `tests.test_demo_accounts` against the isolated backend test service.
