# Subscription API contract

TG Bot talks to a subscription backend through `HttpSubscriptionProvider`
(`src/services/http_provider.py`) when `SUBSCRIPTION_BACKEND=http`.

> **Status:** this contract is defined by this project. The adapter is covered by automated tests
> against **mocked HTTP responses**. It has **not** been run against a production backend.
> Integrating a real membership system (for example a membership plugin, a billing platform
> such as Stripe, or a custom CRM) means exposing this endpoint or writing a small adapter that maps the
> system's own API to it.

## Endpoint

```
POST {API_BASE_URL}/v1/subscriptions/verify
Authorization: Bearer {API_TOKEN}
Content-Type: application/json
Accept: application/json
```

Request body:

```json
{ "user_id": "100002", "email": "pro.demo@example.com" }
```

- `user_id`: 1–20 digits (validated by the bot before the call).
- `email`: trimmed and lower-cased by the bot.
- The email is sent in the body rather than the query string, so it does not end up in server access logs.

## Responses

| HTTP | Body | Bot outcome |
|---|---|---|
| 200 | `{"verified": true, "subscription": {...}}` | Verified, expired or inactive (see below) |
| 200 | `{"verified": true, "subscription": null}` | No subscription |
| 200 | `{"verified": false}` | Invalid credentials (generic message, counts toward lockout) |
| 422 | any | Invalid credentials |
| 401 / 403 | any | Service unavailable; an error is logged about the bot's API credentials |
| 404 | any | Service unavailable; an error is logged (probably a wrong `API_BASE_URL`) |
| 429 / 5xx, timeout, connection error | — | Retried up to `API_MAX_RETRIES` times (backoff 0.5 s, 1 s, 2 s …), then service unavailable |
| 200 with a malformed body | — | Service unavailable; the validation error is logged |

`subscription` object:

```json
{
  "status": "active",            // "active" | "expired" | "inactive"
  "tier": "pro",                 // "basic" | "pro" | "premium" (case-insensitive)
  "expires_at": "2030-06-01T00:00:00Z"   // ISO-8601 or null for no expiry; naive = UTC
}
```

A subscription counts as **active** only if `status == "active"` and `expires_at` is null or in the
future. The bot re-checks expiry on every protected action, so a subscription that runs out
mid-session revokes access immediately.

## Why "user ID + email"?

Matching two values the user knows is a lightweight **account-linking check**. It is **not**
proof that the user owns the email address, because no code is sent to that address. If you need
proof of ownership, add a one-time code or magic-link step on the backend.
