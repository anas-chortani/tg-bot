# TG Bot

**A Telegram bot that verifies subscribers and unlocks content by plan, in 10 languages.**

![TG Bot: Telegram authentication and subscription management](assets/screenshots/01_cover.png)

TG Bot is the front door of a paid Telegram community. A member enters their account ID and
email. The bot checks their subscription with a backend service and then shows only the channels
their plan includes: Basic, Pro or Premium. Expired, inactive or unknown accounts are turned away
with a clear next step.

> **Demo mode included.** The bot runs out of the box against fictional accounts, so anyone can
> try every path (success, locked content, expired plan, outage) without a real backend.

---

## Contents

[Business problem](#business-problem) · [Features](#key-features) · [User experience](#telegram-user-experience) ·
[Architecture](#system-architecture) · [Quick start](#installation) · [Demo accounts](#demonstration-mode) ·
[Testing](#testing-and-code-quality) · [Security](#security-considerations) · [Limitations](#current-limitations)

## Business problem

Trading groups, online academies and premium-content communities often sell access through a
website but deliver the content on Telegram. Checking every member by hand is slow and error-prone,
and it doesn't scale. Expired members keep access, new members wait, and support gets the same
questions over and over.

## Solution

TG Bot automates the access check:

1. The member signs in inside Telegram with the account details from the website.
2. The bot asks the subscription backend whether the member exists, which plan they have, and whether it's still active.
3. The member gets a dashboard with only the channels their plan includes. Higher-tier channels are visibly locked and come with an upgrade link.
4. Access is re-checked on every action, so an expired plan or an idle session is revoked immediately.

## Key features

| Area | What it does |
|---|---|
| **Sign-in flow** | Guided 2-step conversation (User ID → email) with input validation, cancel/restart at any point, and a returning-user shortcut |
| **Subscription verification** | Pluggable provider: built-in **demo provider** or **HTTP provider** with timeouts, bounded retries and strict response validation ([API contract](docs/API_CONTRACT.md)) |
| **Tiered access** | 5 categories / 19 channels mapped to Basic, Pro and Premium; locked items show the required plan and an upgrade button |
| **Access control** | Every protected button and command re-checks the session and subscription, so crafted or replayed buttons can't bypass sign-in |
| **Security** | Brute-force lockout, inactivity timeout, generic errors (no account enumeration), private-chat only, no personal data in logs |
| **Multilingual** | 10 languages (EN, AR, ES, FR, DE, PT, RU, ZH, HI, TR) for every message, button and the Telegram command menu; the choice is saved per user |
| **Settings** | Language, notification preference, masked profile, log out |
| **Resilience** | Every button press gets an answer, unknown or stale buttons are handled, errors are caught and reported to the user, and failed message edits fall back to a new message |

## Telegram user experience

```
/start
 └─ Welcome ─[🚀 Start]─► Language picker ─[✅ Continue]─► "Enter your User ID"
                                                             └─► "Enter your email"
                                                                  └─► ✅ Verified – Plan: Pro
                                                                       └─► 🎯 Main dashboard
      📊 Crypto  💱 Forex  📈 Stocks  💼 Investment  📰 News  ⚙️ Settings  ❓ Help
        └─ 🎯 Spot   🚀 Futures   📊 CFD   📰 Crypto news        (🔒 = needs a higher plan)
```

Commands: `/start` `/menu` `/status` `/language` `/help` `/cancel` `/logout`

## Authentication workflow

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> AwaitingUserId: Start / Try again
    AwaitingUserId --> AwaitingEmail: valid ID (digits)
    AwaitingUserId --> AwaitingUserId: invalid format
    AwaitingEmail --> Authenticated: verified + active plan
    AwaitingEmail --> Idle: wrong pair / expired / inactive / none / outage
    Authenticated --> Idle: logout, idle timeout, plan expired
    AwaitingUserId --> Idle: /cancel
    AwaitingEmail --> Idle: /cancel
```

Wrong user ID and wrong email get **the same** message, so the bot can't be used to find valid
IDs. After 5 failures the user is locked out for 15 minutes (both values are configurable).

> The user ID + email check links a Telegram user to an account. It does **not** prove that the
> user owns the email address. See [API contract](docs/API_CONTRACT.md#why-user-id--email).

## Subscription verification

| Result | User sees |
|---|---|
| Active plan | ✅ Verified, plan name, expiry date → dashboard |
| Wrong ID / email | Generic error, Try again, Support |
| No subscription | Subscribe button |
| Expired | Renewal message with Subscribe button |
| Inactive / suspended | Contact support |
| Backend down / timeout / invalid response | "Temporarily unavailable" + Try again |

## Multilingual functionality

- Translations are stored as JSON files in `src/locales/` (99 keys per language).
- An automated test checks that every language has every key, the same `{placeholders}` and the same HTML tags.
- Missing keys fall back to English. Unknown languages fall back to `DEFAULT_LANGUAGE`.
- Telegram's command menu is registered per language with `set_my_commands`.
- Non-English texts were AI-translated and have **not yet been reviewed by native speakers**.

## Technology stack

Python 3.11+ · [pyTelegramBotAPI](https://github.com/eternnoir/pyTelegramBotAPI) 4.37 · requests ·
python-dotenv · pytest · pytest-cov · responses · Ruff · GitHub Actions

## System architecture

```mermaid
flowchart LR
    U[Telegram user] <--> TG[Telegram Bot API]
    TG <--> B[Dispatcher<br/>thread pool]
    B --> R[Router]
    R --> G{Auth guard}
    G -->|allowed| H[Handlers]
    G -->|denied| S[Sign-in screen]
    H --> SS[(Sessions)]
    H --> PS[(Preferences)]
    H --> I[i18n · 10 locales]
    H --> P[[Subscription provider]]
    P --> D[Demo provider]
    P --> HP[HTTP provider] --> API[(Subscription API)]
```

More detail, including the sign-in sequence and design decisions:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## API integration architecture

`SubscriptionProvider` is a one-method interface, `verify(user_id, email) -> VerificationResult`,
so the backend can be swapped without touching any Telegram code.

- **`DemoSubscriptionProvider`**: fictional in-memory accounts, no network.
- **`HttpSubscriptionProvider`**: `POST /v1/subscriptions/verify` with a Bearer token,
  a 5 s timeout, retries on timeouts, connection errors, 429 and 5xx (exponential backoff),
  no retries on 4xx, and strict validation of the JSON schema, dates and enums. Anything
  unexpected is handled safely as "service unavailable".

## Repository structure

```
tg-bot/
├── src/
│   ├── bot.py              # app factory + entry point
│   ├── app.py              # dependency container, edit-or-send helper
│   ├── config/             # settings (.env validation), content catalog & tiers
│   ├── handlers/           # router, auth, language, menu, settings
│   ├── middleware/         # auth guard for protected actions
│   ├── keyboards/          # inline keyboard builders
│   ├── services/           # subscription providers, sessions, preferences
│   ├── models/             # Tier, Subscription, VerificationResult, Session
│   ├── locales/            # en/ar/es/fr/de/pt/ru/zh/hi/tr .json
│   └── utils/              # logging, privacy helpers (masking, validation)
├── tests/                  # 176 tests (offline Telegram + mocked HTTP)
├── docs/                   # architecture, API contract
├── examples/               # channels.example.json
├── assets/screenshots/
├── .github/workflows/ci.yml
├── .env.example
├── requirements.txt / requirements-dev.txt
└── run.py
```

## Installation

Requirements: Python 3.11 or newer, and a Telegram bot token for a **development** bot
(create one with [@BotFather](https://t.me/BotFather): `/newbot`).

**Windows (PowerShell)**

```powershell
git clone <repo-url> tg-bot
cd tg-bot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
notepad .env        # paste BOT_TOKEN, keep SUBSCRIPTION_BACKEND=demo
python run.py
```

**macOS / Linux**

```bash
git clone <repo-url> tg-bot && cd tg-bot
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # then edit BOT_TOKEN
python run.py
```

## Environment configuration

| Variable | Default | Purpose |
|---|---|---|
| `BOT_TOKEN` | — | Telegram bot token (required to run) |
| `SUBSCRIPTION_BACKEND` | `demo` | `demo` or `http` |
| `API_BASE_URL` / `API_TOKEN` | — | Required when backend is `http` (HTTPS only; `http://localhost` allowed) |
| `API_TIMEOUT` / `API_MAX_RETRIES` | `5` / `2` | HTTP reliability settings |
| `SESSION_TIMEOUT` | `3600` | Seconds of inactivity before sign-out |
| `MAX_FAILED_ATTEMPTS` / `LOCKOUT_MINUTES` | `5` / `15` | Brute-force protection |
| `SUBSCRIBE_URL` / `SUPPORT_URL` | example.com | Links on Subscribe/Upgrade/Support buttons |
| `CHANNELS_FILE` | — | Optional JSON of channel invite links (see `examples/`) |
| `DEFAULT_LANGUAGE` | `en` | Language before the user picks one |
| `LOG_LEVEL` / `WORKER_THREADS` | `INFO` / `4` | Operations |

Invalid configuration stops the bot at startup with a clear message that never includes secret values.

## Demonstration mode

With `SUBSCRIPTION_BACKEND=demo`, the bot shows a 🧪 *Demo mode* banner and accepts only these
**fictional** accounts:

| User ID | Email | Result |
|---|---|---|
| 100001 | basic.demo@example.com | ✅ Basic, expires in 30 days |
| 100002 | pro.demo@example.com | ✅ Pro, expires in 30 days |
| 100003 | premium.demo@example.com | ✅ Premium, no expiry |
| 100004 | expired.demo@example.com | ⌛ Expired |
| 100005 | inactive.demo@example.com | ⏸ Inactive |
| 100006 | nosub.demo@example.com | ⚠️ No subscription |
| 100099 | outage.demo@example.com | 🛠 Simulated backend outage |
| anything else | | ❌ Generic "couldn't verify" |

Channel screens show demo text instead of real content. No trading signals or market news are
generated.

## Usage

1. Open your development bot in Telegram and send `/start`.
2. Tap **Start**, choose a language and tap **Continue**.
3. Enter `100002`, then `pro.demo@example.com`.
4. Browse the categories. Pro-only channels open; Premium channels (Oil, Halal investing) are locked.
5. Open **Settings** to change the language, toggle notifications, view your profile or log out.
6. Try `100004` / `expired.demo@example.com`, or a wrong email, to see the denial paths.

## Testing and code quality

```powershell
pytest --cov            # 176 tests, ~1 s, no network
ruff check .
ruff format --check .
```

Latest local run (Windows, Python 3.14.7): **176 passed, 0 failed, 0 skipped. Coverage 98.16%
(coverage.py, lines + branches combined). Ruff lint and format: clean.** The suite also passes with
no `.env` file and with all network sockets blocked.

| Layer | How it is tested |
|---|---|
| Conversation flows | Real update JSON pushed through pyTelegramBotAPI's dispatcher; Telegram API replaced by an in-process fake (`apihelper.CUSTOM_REQUEST_SENDER`) |
| HTTP provider | `responses` mocks: success, every status code, retries/backoff, timeouts, malformed JSON, schema errors, no secrets in logs |
| Access control | Every protected callback without a session, session timeout, plan expiring mid-session, lockout |
| i18n | Key/placeholder/HTML-tag parity across all 10 languages, fallbacks |
| Config | Validation errors, HTTPS enforcement, secrets hidden from `repr` |
| Log safety | Bot tokens (incl. URL-encoded) and chat IDs redacted from every log line and traceback |

The CI workflow runs the same checks on Python 3.11–3.14 with no Telegram token or API credentials.

### Live validation

On 2026-12-05 the bot ran against the real Telegram Bot API (a private development bot, driven
from Telegram Desktop) with `SUBSCRIPTION_BACKEND=demo`. **50 of 50 scripted checks passed**,
each confirmed by reading the bot's reply on screen (screenshots kept for every scenario):

| Area | Covered |
|---|---|
| Sign-in | `/start` → ID → email → verified dashboard; wrong ID/email pair rejected |
| Access control | Basic, Pro and Premium accounts; locked channels and upgrade prompt; Premium sees nothing locked |
| Account states | Expired, inactive, no subscription, simulated backend outage with retry |
| Navigation | Sections, channels, Back / Main menu, Help, FAQ |
| Settings | Notification toggle (persisted), masked profile, language switch |
| Languages | Language picker; Arabic (right-to-left) and Spanish screens |
| Session security | Logout; stale buttons and `/menu` refused afterwards; lockout after 3 failed attempts and release after the window; idle-session expiry |

The production subscription API was not used. Lockout and expiry were run with shortened limits
(`MAX_FAILED_ATTEMPTS=3`, `LOCKOUT_MINUTES=1`, `SESSION_TIMEOUT=60`).

## Screenshots

Captured from a live run on 2026-12-05: Telegram Desktop talking to a development bot through
the real Telegram Bot API, with the built-in **demo backend** (fictional accounts).

| | |
|---|---|
| ![Authentication workflow](assets/screenshots/02_authentication.png) | ![Subscription access control](assets/screenshots/03_access_control.png) |
| ![Multilingual interface](assets/screenshots/04_multilingual.png) | ![Dashboard and settings](assets/screenshots/05_dashboard_settings.png) |
| ![Architecture](assets/screenshots/06_architecture.png) | ![Testing and reliability](assets/screenshots/07_testing.png) |

## Security considerations

- `.env`, logs, runtime data and API collections are git-ignored; `.env.example` contains no secrets.
- Protected actions re-check authorization server-side on every request.
- No account enumeration, brute-force lockout, inactivity timeout.
- Telegram IDs are hashed in logs, user IDs are masked, and emails are never logged.
- Only HTTPS backends are accepted (plain HTTP only for `localhost` development).
- The HTTP client never logs the token, the request body or exception messages that might contain URLs.

## Current limitations

- **The HTTP provider has only been tested against mocked responses**, never a production subscription backend.
- Email matching is not proof of email ownership (no OTP / magic link).
- Sessions are in memory (a restart signs users out); preferences are a local JSON file (single instance).
- Notification preference is stored, but no notifications are sent.
- Channel content is a placeholder unless real invite links are configured. The bot does not create per-user invite links or remove expired members from channels.
- Translations other than English have not been reviewed by native speakers.

## Future improvements

- Redis/PostgreSQL session and preference storage for multi-instance deployments.
- One-time invite links per member and automatic removal on expiry (`createChatInviteLink`, `banChatMember`).
- Expiry reminder notifications using the stored preference.
- OTP email verification; admin commands; Docker image and webhook deployment.

## Authorship and AI assistance

The original bot was designed and written by the repository author. The 2026 refactor (modular
architecture, provider abstraction, security hardening, complete translations, the test suite, CI
and this documentation) was done by the author with AI assistance (Claude Code by Anthropic). All
changes were run and tested locally.

## License

Copyright © the TG Bot author. **All rights reserved.** Published for portfolio evaluation only.
See [LICENSE](LICENSE).
