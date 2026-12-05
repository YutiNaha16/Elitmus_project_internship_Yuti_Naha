# Covalent

> ### Try the live demo
> - **Website:** https://covalent-olive.vercel.app
> - **Guide:** https://covalent-olive.vercel.app/guide.html (every screen explained, plus a 10-minute demo script)
> - **How to get in (no sign-up needed):** open the website, click **Continue with eLitmus**, then tap **Use** next to any demo profile and click **Allow and continue**. Start with **Priya**.
> - To test the login form instead, type eLitmus ID `E2200101` and password `covalent-demo`.
> - To try another profile, tap **Switch profile** in the strip at the top of the page.
>
> All profiles are fictional, and the shared demo resets to its starting point every day at 4 am IST.

Covalent is a verified dating app for early-career professionals from the eLitmus 2020–23 batches. It was built for the eLitmus "Start-up founder of a dating app" assignment.

- **Stack:** Python 3.12 · Flask · SQLAlchemy · Jinja2 · Postgres (Neon) · plain CSS and JS. There's no front-end build step.
- **Runs on:** Vercel (serverless Python), or locally with SQLite and no setup.
- **Layout:** works on phones (installable PWA) and on desktop (sidebar navigation and a two-pane chat).

---

## 1. Run it locally (2 minutes)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
flask --app api/index.py run --debug
```

Open http://127.0.0.1:5000. The first start creates `covalent.db` (SQLite) and fills it with fictional demo profiles.

Run the tests (24 tests covering auth, privacy, safety, payments and admin):

```bash
pytest -q
```

Reset the demo data (or, on Vercel, sign in as `STAFF01` and click **Reset demo data** in the admin sidebar):

```bash
flask --app api/index.py seed --reset
```

To use a local Postgres instead of SQLite, set `DATABASE_URL=postgresql://user:pass@localhost:5432/covalent`.

---

## 2. Deploy to Vercel with Neon Postgres

### Step 1: Push the code to GitHub
Create an empty GitHub repository, then run the following from this folder:
```bash
git init && git add . && git commit -m "Covalent MVP"
git branch -M main
git remote add origin https://github.com/<you>/covalent.git
git push -u origin main
```

### Step 2: Create the Vercel project
1. Go to https://vercel.com/new and **import** the repository.
2. **Framework preset:** choose *Other*. Leave the build command, output directory and install command empty. Vercel reads `vercel.json` and `requirements.txt` by itself.
3. Don't deploy yet. Do Steps 3 and 4 first, or expect the first deploy to fail and redeploy after them.

### Step 3: Add a Neon database
**Option A (easiest):** in the Vercel project, open **Storage → Create Database → Neon (Serverless Postgres)**. Choose the region closest to India and connect it to the project. Vercel adds `DATABASE_URL` (and `POSTGRES_URL`) to your environment variables automatically. The app reads either one.

**Option B:** create a project at https://console.neon.tech and copy the **pooled** connection string (its host contains `-pooler`). In Vercel, open **Settings → Environment Variables** and add it as `DATABASE_URL`.

### Step 4: Add the secret key
Under **Settings → Environment Variables**, add:

| Name | Value |
|---|---|
| `SECRET_KEY` | A long random string. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SEED_DEMO` | `1` to create the demo profiles on first boot (the default), or `0` for an empty database |

The app refuses to start on Vercel without `SECRET_KEY`, so the session cookies can't be signed with the development key by mistake.

### Step 5: Deploy
Click **Deploy** (or **Redeploy** after adding the variables). The first request creates the tables and the demo data, so allow it about 5 seconds. Open the URL and choose **Continue with eLitmus**.

Optional: under **Settings → Functions → Region**, choose the region nearest your Neon database (for example `bom1` Mumbai or `sin1` Singapore) to keep latency low.

### Troubleshooting
| Symptom | Fix |
|---|---|
| `RuntimeError: Set SECRET_KEY…` in the logs | Add `SECRET_KEY` and redeploy. |
| Data disappears between visits | `DATABASE_URL` isn't set, so the app fell back to temporary SQLite in `/tmp`. Add Neon (Step 3). |
| `too many connections` | Use Neon's **pooled** connection string (`-pooler` in the host). |
| Page styles missing | Check that the `public/` folder was committed. Vercel serves `public/static/*` directly. |

---

## 3. Demo accounts

Every account uses the password `covalent-demo`. The sign-in page lists them as one-tap buttons.

| eLitmus ID | Who | What to try |
|---|---|---|
| `E2200101` | **Priya**, Hyderabad, onboarded | Today's picks; a chat with a scam message (warning shown); a date plan from Arjun to accept; Share My Date; perks; Plus checkout |
| `E2100417` | **Arjun** | The other side of Priya's match |
| `E2300555` | **Neha**, new | The full sign-up and onboarding flow |
| `E1900123` | **Vikram**, batch 2019 | Refused politely by the launch-batch check |
| `STAFF01` | **Meera**, Trust & Safety admin | Moderation queue (ban, restrict, warn), partners and perks, city launches, audit log |

Suggested 5-minute walkthrough for evaluators:
1. Sign in as Priya.
2. On **Today**, see the bond-line badges and the "Why you and …" reasons, then like someone with a note.
3. In **Chats**, open Rakshit: the investment-scam warning appears. Report him.
4. Open **Arjun**, accept the date, create a Share My Date link (open it in a private window), and start the check-in timer.
5. Go to **Perks**: the first-date café perk is now unlocked. Get a code.
6. In **You → Covalent Plus**, run the sandbox UPI checkout, then cancel renewal in one tap.
7. Sign out and sign in as **Meera** (`STAFF01`). Rakshit's report is in the queue; ban him.

---

## 4. What's real and what's simulated

| Area | In this build |
|---|---|
| eLitmus login | **Simulated identity provider** (`/mock-elitmus/*`) following a real authorization-code flow: `state` check, signed short-lived codes, single-use code redemption. Only name, an over-18 flag, college, batch and email are shared, never pH scores. To go live, replace `covalent/services/elitmus.py` with eLitmus's real OpenID Connect endpoints. |
| Liveness check | Simulated pass. The data model stores only the pass or fail result, as a real vendor integration would. |
| Payments | **Sandbox UPI checkout.** Plans, renewal dates, the 24-hour reminder text and one-tap cancel follow RBI's e-mandate rules. Swap `confirm_sandbox` for Razorpay order creation plus signature verification to go live. |
| Work-email codes | The code appears in a "demo inbox" banner instead of being emailed. |
| SOS / check-in alerts | The UI and timers work, and the button dials 112. Alerts to trusted contacts are not actually sent. |
| Photos | Coloured placeholders with the person's initial. Uploads would go to Vercel Blob or S3 behind signed URLs. |
| Chat | Real, stored in Postgres. New messages arrive by polling every 3 seconds, because Vercel functions can't hold WebSockets. |

---

## 5. Security and privacy (how the requirements are met)

- **Identity:** every member comes from eLitmus. A ban signs the member out everywhere (`session_version`) and blocks their eLitmus identity from rejoining.
- **Sessions:** signed, `HttpOnly` cookies with `SameSite=Lax`; `Secure` on Vercel. The session is replaced at sign-in to prevent fixation. Members can sign out on all devices.
- **CSRF:** every POST checks a per-session token, sent as a form field or as the `X-CSRF-Token` header for fetch requests.
- **Authorisation:** every profile, chat, date plan, payment and poll request checks that it belongs to the signed-in member, so other members' IDs return 404. Tests cover this.
- **Location privacy:** members pick a neighbourhood, and the server stores only a ~1 km grid cell. Other members only ever see a band ("Under 5 km", "5–15 km", "Same city"), so trilateration doesn't work.
- **Hidden from colleagues:** people with the same work-email domain (stored as an HMAC, never the address) or the same college and batch never see each other while the setting is on. It's on by default.
- **Safety rules:** scam, investment, OTP and "move to WhatsApp" patterns in chat show a warning to the recipient and auto-file a report for moderators. Bios and prompts can't contain phone numbers, emails or social handles.
- **Rate limits** on sign-in, likes, messages, reports, perk codes and exports. The counters are stored in the database because serverless instances share no memory.
- **Headers:** a strict Content-Security-Policy (no inline scripts), `X-Frame-Options: DENY`, `nosniff`, Referrer-Policy, Permissions-Policy, and HSTS in production.
- **DPDP-style controls:** consent logged separately for each purpose with a notice version, a privacy dashboard, JSON data export, two-step account deletion, and a published grievance contact.
- **Audit log** of logins, consent changes, reports, moderation actions and payments. IP addresses are stored only as salted hashes.
- **Open redirects** are blocked on every `next` parameter.

## 6. Project layout

```
api/index.py              Vercel entry point (WSGI `app`)
vercel.json               rewrites everything to the Flask function; static files come from public/
covalent/
  __init__.py             app factory, filters, error pages, DB init and seeding
  config.py               environment config (DATABASE_URL, SECRET_KEY…)
  models.py               SQLAlchemy models
  security.py             sessions, CSRF, rate limits, headers, audit
  seed.py                 fictional demo data
  services/               matching, location privacy, safety rules, payments, mock eLitmus identity provider
  views/                  auth, onboarding, discover, chat, dates, perks, account, admin
  templates/              Jinja2 templates (from the UI mockups)
public/static/            CSS (design tokens, light and dark), JS, PWA manifest, icon
public/sw.js              service worker (caches static assets only, never personal pages)
tests/                    pytest suite
```

## 7. Known limits of the MVP
- Polling is fine for a demo but costs a request every 3 s per open chat. Move to Pusher or Ably (or a WebSocket host) at scale.
- Matching is rule-based and explainable. A learned ranking model is on the roadmap (requirement CP-07).
- Demo data is fictional. Turn `SEED_DEMO` off before using the app with real people.
