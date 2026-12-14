# Topline Solar CRM: handover notes for Claude

Read this first. It describes what is built, how it is set up, what is left, and the rules the owner set.
**This repository is PUBLIC.** Never commit passwords, the database password, the Supabase service-role key,
tokens or backup passphrases. See "Secrets" below for where each one lives.

## The business and the owner
- Topline Solar: rooftop solar EPC company in North Bihar. Office in **Purnea** (older notes may say Kishanganj; Purnea is correct).
- About 15 installations a month today, goal 20 confirmed orders a month. Most work used to be on Excel and paper.
- The owner ("Master") is not a developer. Talk in plain words, give click-by-click steps, and give exact lines to paste.
- Use they/them for the owner.

## Owner's standing rules (do not break these)
1. **Money privacy:** total revenue, profit, margins, per-project spend and profit are **owner-only**: screens, reports, Excel exports and the API. The office manager sees one project's money at a time (to answer customers), never company totals.
2. **Sample data for now:** prices, company details, bank and GSTIN in the app are SAMPLE values (`app_settings.company.is_sample = true`, values tagged "(sample)"). The owner will send real ones later.
3. **Quotation PDF:** the owner dislikes the current design. Keep it until they send their own template; then make the CRM fill that template.
4. **Supabase free plan**, but every project's data must be saved reliably: audit log, soft delete, locked completed projects, nightly encrypted backups.
5. **Ask before anything that can't be undone:** changes to the live database, deleting data, merging into `main` (which deploys to production). Get the owner's written OK naming the action.
6. Show the owner a working link to try before moving on to the next step.
7. Never push to `Aditya3045v/solartopline` (older, unrelated work).

## What is built (all live)
All 4 build steps from the scope are done and merged to `main`:
1. **Foundation and leads:** mobile + password login, 4 roles, settings, leads (list, Kanban, lead page), follow-ups, Excel import, partner lead entry.
2. **Customers and projects:** convert lead → customer + project, PM Surya Ghar 10-step tracker, checklists, documents (upload, verify, versions), subsidy and bank-loan tracking, site survey, locked completed projects, trash with owner-only restore.
3. **Quotations and money:** price list, quotation with branded PDF and WhatsApp share, revisions (version numbers), money in/out, dues, office expenses, customer payment statements, referral-partner commissions (auto-created at Net Metering).
4. **Dashboard and reports:** owner dashboard, Excel reports with one-click export, tasks.

Roles: **Owner**, **Office Manager**, **Sales Executive**, **Referral Partner**. Access is enforced in the database (row-level security), not only in the UI.

### Live URLs
- App: https://topline-solar-crm.vercel.app (Vercel, auto-deploys every push to `main`; preview deploy per pull request)
- The old GitHub Pages copy (mnglm01.github.io/ToplineSolar-CRM) is retired; its workflow was removed.

### Current live data (2026-12-15)
- Test data was deleted. One record kept: lead TL-00044 / customer TC-00008 / project TP-00008 "Aditya Poddar" (not marked test; the owner hasn't said to delete it). New leads continue at TL-00045; quotation and money numbers restart at 1.
- Users: only the owner login. Staff logins are created by the owner on the Users page.
- Two orphan test files remain in storage bucket `crm-files` (a test quote PDF and a photo). Harmless; delete from the Supabase dashboard → Storage if wanted.

## Tech stack and structure
- React 18 + Vite 5 + TypeScript + Tailwind, react-router 6, @tanstack/react-query 5, supabase-js 2, @react-pdf/renderer (PDFs), write-excel-file / read-excel-file.
- Brand tokens in `tailwind.config.js`: navy #0A1F3C, orange #F58220, blue #2D6CDF, amber #FFB81C, font Inter. PDF fonts in `public/pdf`.
- Backend: Supabase (Postgres + RLS, Auth, Storage bucket `crm-files`, one Edge Function).

```
src/
  App.tsx              routes; role-gated pages
  lib/supabase.ts      client; cleans the VITE_ env values and falls back to the built-in public URL/key
  lib/auth.tsx         session, profile, role permissions (p.assignLeads, p.manageUsers, ...)
  lib/fetchAll.ts      pages through results past Supabase's 1,000-row limit; use it for any list that can grow
  lib/projects.ts      PROJECT_COLS: explicit project columns (see "projects.total_cost" below)
  lib/money.ts, quotes.ts, reports.ts, dashboard.ts, leads.ts, tasks.ts, pdf.tsx, estimate.ts (subsidy/EMI/kW)
  pages/               Today, Leads, LeadDetail, SiteSurvey, Followups, Projects, ProjectDetail, Quotes, QuoteDetail,
                       Money, Dashboard, Reports, Tasks, Partners, PartnerHome, PendingDocuments, Import, Users, Settings, Trash
  components/          sheets (forms), project/*, money/*, settings/*, tasks/*
supabase/migrations/   0001 … 0008, applied in order (all applied live)
supabase/functions/manage-users/   bootstrap first owner, create/update users, reset passwords (owner only)
.github/workflows/     keep-awake.yml (pings Supabase every 3 days), nightly-backup.yml (encrypted pg_dump)
vercel.json            SPA rewrite to index.html
```

### Database rules to know before changing anything
- **Login:** mobile + password. A mobile maps to the email `<mobile>@users.toplinesolar.app` (no SMS provider). These emails can't receive mail, so there is no "forgot password" email: the owner resets passwords on the Users page, or you reset via SQL on `auth.users` with `crypt(..., gen_salt('bf'))` after the owner's OK. Changing a password signs that user out everywhere.
- **Helpers used by policies:** `my_role()`, `is_owner()`, `is_staff_admin()` (owner or office manager), `can_see_project/lead/quote/txn()`, `my_partner_id()`. In policies wrap them as `(select fn())` so they run once per query.
- **Never** use a `can_see_x(id)` self-lookup inside the same table's own select policy: it breaks `insert … returning` (fixed in 0007).
- **projects.total_cost is not selectable** by app users (0008 revoked table SELECT and granted every other column). Any `select("*")` on `projects` fails with "permission denied". List columns explicitly (`PROJECT_COLS`) and read the value with `rpc("project_value", { p })`. **If you add a column to `projects`, add it to the GRANT too.**
- Office manager: sees only the money entries they recorded in the transactions list; one project's entries via `rpc("project_txns", { p })`; `dues_list()` returns null cost/received for non-owners.
- Sent quotations can't go back to Draft (trigger `quotations_no_redraft`); changes need a revision.
- Every insert/update/delete is written to `audit_log`. Leads are never hard-deleted (trash). Guard triggers check `is_owner()` from the JWT, so admin SQL that deletes data must set `request.jwt.claims` to the owner's user id inside the transaction.
- Supabase returns max 1,000 rows per request: page with `.range()` and a stable order (`fetchAll`).

## Environments and configuration
| What | Value / where |
|---|---|
| Supabase project | name `topline-solar-crm`, ref `lryxmzgmgeelzdtsbtse`, org "Topline Solar", region ap-south-1 (Mumbai), **free plan** |
| Supabase URL | `https://lryxmzgmgeelzdtsbtse.supabase.co` (public) |
| Anon / publishable key | public by design; already built into `src/lib/supabase.ts` as the fallback. Also in Supabase → Project Settings → API |
| Vercel | project `topline-solar-crm`, team `krmangalamconnect-3119`, Git-connected to this repo, framework Vite, Hobby plan |
| Vercel env vars | `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` in Vercel → Project → Settings → Environment Variables. Optional: the code falls back to the built-in public values |
| Local dev | `cp .env.example .env`, fill the two values, `npm install`, `npm run dev` → http://localhost:5173 |
| Owner's Mac copy | `~/Desktop/Claude code/topline-crm` (may be on an older branch: `git checkout main && git pull`) |
| Build check | `npm run build` (runs `tsc --noEmit` then `vite build`) |
| Supabase Auth | "Allow new users to sign up" must stay OFF (staff accounts are created by the owner) |
| Free-plan pause | the database pauses after 7 days with no traffic; `keep-awake.yml` prevents it. If the app hangs on a spinner, restore the project in the Supabase dashboard |

## Secrets (none are stored in this repo)
| Secret | Where it lives | Status |
|---|---|---|
| Supabase database password | Supabase dashboard → Project Settings → Database (owner can reset it there) | owner's account |
| Supabase service-role key | Supabase → Project Settings → API. Used only inside the `manage-users` Edge Function (Supabase injects it) | never put in the frontend or repo |
| `SUPABASE_DB_URL` (GitHub Actions secret) | Supabase → Connect → "Session pooler" URI with the DB password | **NOT ADDED YET: nightly backup is failing** |
| `BACKUP_PASSPHRASE` (GitHub Actions secret) | any long password the owner keeps safe; needed to open a backup | **NOT ADDED YET** |
| Owner login password | only the owner knows it | reset from SQL only with written OK |

How a new Claude session gets access: connect GitHub (this repo) and the **Supabase connector** on the owner's Claude account (it gives SQL, migrations, logs and Edge Function deploys without any key). Vercel needs no access: it deploys on merge to `main`.

## Testing
- Local database test harness in `tests/db/` (PostgreSQL 16 with Supabase stubs, 10,000 mock leads, 226 role/workflow checks): `bash tests/db/build.sh && sudo -u postgres python3 tests/db/rls_tests.py /tmp/results.json`. Add new migrations to the list in `build.sh`. To test changes to access rules on the live project, run SQL as a role inside a transaction that you roll back (e.g. a `do $$ … raise exception … $$` block), setting `request.jwt.claims` to the user id.
- Last run (2026-12-15, after 0008): every high-severity check passes; the open items below account for the remaining failures.

## What is left
**Waiting on the owner**
- Add the two backup secrets (`SUPABASE_DB_URL`, `BACKUP_PASSPHRASE`) in GitHub → Settings → Secrets and variables → Actions. Then run "Nightly backup" once by hand.
- Real price list, company details, bank, GSTIN, and their quotation template.
- Say whether "Aditya Poddar" (TL-00044) is real or should be deleted.
- Real staff names/mobiles to create logins.

**Open bugs from the 2026-11-17 test report** (bugs 1–5 fixed in PR #7):
- Medium: 6 Kanban loads only newest 500 leads, counts wrong past 500 · 7 sales still see a lead they created after it is reassigned · 8 a document can be moved out of a locked project · 9 an unlocked completed project never re-locks · 10 commission stays pending after the project is cancelled · 11 lead can be marked Lost without a reason · 12 a lead's WhatsApp/alt number can be reused as another lead's main number · 13 partners can read all staff names/phones and internal notes on their own leads · 14 lead list slow with many concurrent sales users (use `(select auth.uid())` in leads policies) · 15 role sync can re-activate a deactivated user.
- Low: 16 sales can link follow-ups/docs/tasks to records they can't see · 17 timeline notes can be saved under another user's name · 18 no warning for payments above project cost; payments allowed on trashed projects · 19 commission not recalculated when kW/cost change; commission payment without project doesn't reduce pending · 20 1–3 paise rounding difference screen vs server; negative qty accepted · 21 Lost lead can be converted; negative monthly bill accepted · 22 raw database error when two people act on the same quote/lead at once.
- Small gaps: dashboard target is hard-coded at 15 installs/month (goal is 20 confirmed orders; make it editable in Settings); server accepts subsidy on commercial quotes; no browser click-through test as each role yet.

**Later (agreed scope, not started):** automatic WhatsApp/SMS (needs Interakt/AiSensy-type account), lead capture from Facebook/Instagram/website/IndiaMART/Justdial, electricity-bill reader, lead scoring, sales targets, after-sales service/AMC, GST invoices, stock, CIBIL check.
**Not planned unless asked:** online shop/POS, HR/payroll, website CMS, 3D roof design, customer portal, franchise portal.

## Working conventions
- Work on a branch, open a pull request into `main`, check the Vercel preview status, then ask the owner to OK the merge. A database migration must be applied together with the merge when the app depends on it.
- New migrations go in `supabase/migrations/NNNN_name.sql`, numbered after 0008.
- Plain language in UI text and messages to the owner; Hindi-friendly WhatsApp messages already used in Money/Dues.
