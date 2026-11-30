# Landing and authentication

A human can enter from the public landing page, create an account, return to the requested protected page, and keep the session across reload.

## Sub-features

- `landing-entry` verifies the signed-out **进入房间** and **登录** paths.
- `landing-signed-in` verifies that a signed-in user returns to `/home` rather than the login form.
- `auth-gate` verifies protected-route redirect, safe `next` handling, registration, logout, password rejection, login, and reload.
- `first-run-onboarding` verifies the zero-room focused first screen and its real three-step progress.
- `auth-providers` verifies optional email-code and Google entry paths when separately configured fixtures exist.

## How to get to it (user POV)

- Signed out at `/`, select **进入房间** in the main navigation, hero, or closing section. Each opens `/login?next=%2Fhome`; **登录** opens `/login`.
- Signed in at `/`, those entry controls instead return to `/home` even if the navigation label still says **登录**.
- Open `/home` or `/setup` while signed out. Login preserves an in-site `next` path, query, and hash; unsafe or login-recursive targets fall back to `/home`.
- A zero-room signed-in user sees the focused onboarding card: one primary **用模板开第一个房间** action, one invite-link secondary action, and real progress for room/helper/teammate. The ordinary header actions are intentionally not the first focus.

## Driving it with browser-harness

Preconditions: doctor passes for a new instance. The driver creates a unique `parlor_verify_<hex>` account for every iteration.

1. Run `.cursor/skills/verify-parlor/scripts/drive-auth.sh "$PARLOR_RUN"` from the repo root. It verifies the signed-out landing links, **登录**, protected redirect, 390px username-login touch geometry, registration, logout, password rejection, successful login, and session after reload. Expect accessibility snapshots, HTTP 200 for `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, and each single `GET /api/v1/home-summary`, HTTP 401 for the incorrect password, and the same dynamic username with `human|t` in `01-auth-db.txt`.
2. Inspect the post-registration evidence for the focused onboarding card: one primary template action, invite-link paste input, no MCP client picker, and no cloud-Agent choice. After room/helper/team verification, revisit `/home` or `/setup` and confirm the progress steps reflect real backend state.
3. With an isolated email or Google fixture supplied, open `/login` and use the controlled inbox or dedicated test identity. Verify registration and later login separately. The standard disposable stack intentionally has both providers disabled; do not claim them covered by the baseline doctor.
4. Exercise redirect safety with `/login?next=%2Fsetup` and an unsafe scheme-relative target. The former returns to `/setup` after login; the latter falls back to `/home`.

## Gotchas

- The login page can contain password, email-code, and Google modes. Provider visibility is dynamic; record the fixture configuration before judging copy.
- The current login copy separates existing-account login from first-time registration. Do not treat password login as an automatic account-creation promise; if that copy regresses, record the disagreement as a product gap.
- Auth response bodies contain access tokens. Preserve HTTP statuses and limited SQL projections only.


## Wave 12A live regression note

The automated path now scans any visible `role=alert` for the current exact copy **账号或密码错误，请检查后重试**. It writes the generated username to `01-auth-user.json` and compares the SQL projection dynamically. This keeps the proof tied to the current login page's inline error surface instead of stale copy.

## Wave 20C/22 live regression additions

The authenticated `/home` proof is tied to the current one-request contract: successful registration and reload must each observe `GET /api/v1/home-summary`, not the legacy `GET /api/v1/rooms` fanout. The first-run onboarding card may collapse once real progress exists; detailed collapse behavior and the exact no-fanout network proof live in feature 09.
