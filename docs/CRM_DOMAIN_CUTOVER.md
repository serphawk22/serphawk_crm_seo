# CRM domain cutover

The shared CRM platform uses `https://crm.serphawk.in`. Each active reservation in `tenant_domains` uses `https://<slug>.crm.serphawk.in`. Approach uses `https://approach.crm.serphawk.in`. The cutover reuses the existing CRM Vercel project, Railway backend, and database.

## Prepare

1. Record the current Vercel and Railway deployments and Vercel domain bindings. Keep the MilesWeb registration and Vercel nameservers. Preserve explicit infrastructure, email, and verification records.
2. On the CRM Vercel project verify `crm.serphawk.in` and add `*.crm.serphawk.in`. Wait for Vercel to issue TLS for the nested wildcard. Check HTTPS on Approach and a previously unused name. Check the exact `dapros.crm.serphawk.in` binding separately if it will be used after the owner releases it from its prior project.
3. In the existing Google OAuth client, add JavaScript origin `https://crm.serphawk.in` and callback `https://crm.serphawk.in/api/backend/auth/google/callback`. Keep existing callback registrations during the overlap. Confirm the CRM Turnstile widget authorizes `crm.serphawk.in` and its children.
4. Confirm Approach already has an active `approach` slug in CRM Client Management. Check the other active reservations and any exact Vercel bindings that would take precedence over the wildcard.

## Switch

1. Set `CRM_ALLOW_LEGACY_HOSTS=1` in both the CRM Vercel project and Railway service before deploying the change. Set Railway `FRONTEND_URL=https://crm.serphawk.in`. Keep the existing signing secret identical on the frontend and backend and retain all current production secrets.
2. Deploy Railway, then the CRM frontend. Verify SuperAdmin login on `crm.serphawk.in`. On `approach.crm.serphawk.in`, verify the correct workspace branding, account access, company isolation, Google sign-in, and published lead form when entitled. Check that a new company link uses the nested hostname and an unknown slug shows Company Unavailable.
3. Transfer `serphawk.in` and `www.serphawk.in` to the website project after the CRM and website checks pass. Retire legacy CRM bindings without redirects. Remove `CRM_ALLOW_LEGACY_HOSTS` on both services and redeploy. Old and new origins have separate browser sessions, so users sign in again on the new address.
4. Check continued delivery on the backend's existing webhook host, CRM HTTPS and sign-in, and public website HTTPS and legal pages. If the cutover fails, restore the previous Vercel bindings, deployments and Railway `FRONTEND_URL` from step 1 of preparation.

For signed routing verification, run `node scripts/check-company-proxy-redirect.mjs` and `node scripts/check-auth-navigation.mjs` from `frontend`, then run `tests.test_lead_capture` and `tests.test_demo_accounts` against the isolated backend test service.
