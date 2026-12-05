# Architecture

## Components

```mermaid
flowchart LR
    U[Telegram user] <--> TG[Telegram Bot API]
    TG <-->|long polling| B[TeleBot dispatcher<br/>worker thread pool]
    B --> R[router.py<br/>commands + callback router]
    R --> G{auth_guard<br/>middleware}
    G -->|allowed| H[handlers<br/>auth / language / menu / settings]
    G -->|denied| S1[Sign-in screen]
    H --> K[keyboards]
    H --> I18N[Translator<br/>10 JSON locales]
    H --> SS[(SessionStore<br/>in-memory, TTL, lockout)]
    H --> PS[(PreferenceStore<br/>data/preferences.json)]
    H --> P[[SubscriptionProvider]]
    P --> D[DemoSubscriptionProvider<br/>fictional accounts]
    P --> HP[HttpSubscriptionProvider<br/>timeouts, retries, validation]
    HP -->|HTTPS + Bearer token| API[(Subscription API)]
```

`src/bot.py::build_app()` wires everything together in an `App` container (`src/app.py`).
Every dependency can be swapped in tests, and nothing relies on module-level singletons.

## Sign-in sequence

```mermaid
sequenceDiagram
    actor User
    participant Bot
    participant Sessions as SessionStore
    participant Provider as SubscriptionProvider
    User->>Bot: /start
    Bot-->>User: Welcome (+ Start, Language)
    User->>Bot: Start → choose language → Continue
    Bot->>Sessions: state = AWAITING_USER_ID
    User->>Bot: 100002
    Bot->>Sessions: state = AWAITING_EMAIL
    User->>Bot: pro.demo@example.com
    Bot->>Provider: verify(user_id, email)
    alt verified & active
        Provider-->>Bot: VERIFIED (tier, expiry)
        Bot->>Sessions: AUTHENTICATED
        Bot-->>User: ✅ Verified + dashboard
    else wrong pair
        Provider-->>Bot: INVALID_CREDENTIALS
        Bot->>Sessions: failed_attempts++ (lock after 5)
        Bot-->>User: generic error + Try again
    else expired / inactive / none / outage
        Bot-->>User: specific message + Subscribe / Support / Retry
    end
```

## Conversation states

`IDLE → AWAITING_USER_ID → AWAITING_EMAIL → AUTHENTICATED`. `/cancel`, `/start`, logout,
session timeout and subscription expiry all return the user to `IDLE`, so there is no state a
user can get stuck in.

## Callback routing

Callback data uses `prefix:args`, for example `cat:crypto` or `feat:forex:gold`.

| Prefix | Handler | Protected |
|---|---|---|
| `auth` | start / retry / cancel | no |
| `lang` | pick / set / ok | no |
| `help` | help / FAQ | no |
| `nav`, `cat`, `feat`, `set` | dashboard, categories, channels, settings | **yes** |

The router answers every callback query exactly once, including unknown, malformed and stale
ones, and catches handler exceptions so the user always gets feedback.

## Reliability and security decisions

| Concern | Decision |
|---|---|
| Slow or failed backend | 5 s timeout, bounded retries with backoff, fail-safe "service unavailable"; handlers run in a thread pool so one slow call doesn't block other users |
| Callback forgery / replay | All protected prefixes re-check the session and subscription on every press |
| Account enumeration | One generic message for "unknown ID" and "wrong email" |
| Brute force | Lockout after `MAX_FAILED_ATTEMPTS` (default 5) for `LOCKOUT_MINUTES` (default 15) |
| Stale sessions | Inactivity timeout (`SESSION_TIMEOUT`, default 1 h) |
| Personal data in logs | Telegram IDs are hashed (`tg-xxxxxxxxxx`), user IDs masked, emails never logged |
| Secrets in logs | `RedactingFormatter` strips bot tokens and chat IDs from messages and tracebacks (e.g. network errors that echo Telegram API URLs) |
| Personal data on screen | Profile shows a masked user ID and email; values are HTML-escaped |
| Group chats | Message handlers are limited to private chats so credentials aren't typed in groups |
| Secrets | Loaded from `.env` only, excluded from `repr`, never echoed in error messages |

## Known limitations

- Sessions live in memory, so a restart signs everyone out. For multiple instances, put
  `SessionStore` behind Redis or a database.
- Preferences are a JSON file: fine for a single instance, but not for horizontal scaling.
- Notification preferences are stored but no notifications are sent.
- Channel screens show demo text unless invite links are configured in `CHANNELS_FILE`.
  The bot does not generate per-user invite links or remove users from channels.
