# Example research file

A generic example of the saved file's shape. Values in angle brackets stand for what a real run records.

```markdown
# Inbound webhook endpoint: verification and rate limiting (<date>)

Decision: how the new `/api/webhooks/payments` route verifies senders, and whether to build or
buy rate limiting for it. It writes to the orders table, so it crosses a trust boundary.
Two researchers (verification practice; build vs buy for rate limits), then my own checks.

## Checked by me
- The payment provider signs each delivery with HMAC-SHA256 over the raw body and a
  timestamp header (provider docs, <URL>, page dated <date>, read <date>). Our route parses
  JSON before reading the body (`app/api/webhooks/payments/route.ts:12`), so it must read the
  raw text first.
- The provider's SDK we pin (<package>@<version>) has a verify helper with a 300 s tolerance
  (its source, `<file>:<line>`); latest is <version>, no breaking change in the changelog.
- Our host's edge rate limiting on our plan allows <n> rules (pricing page, <URL>, <date>).

## Researcher 1: webhook verification (as reported, not checked)
Constant-time comparison; reject a timestamp outside the tolerance; record delivery ids to
drop replays; answer 2xx fast and queue the work. Sources S1 to S4.

## Researcher 2: rate limiting, build vs buy (as reported, not checked)
Buy at the edge for per-IP limits; build per-account quotas in the app only if needed.
Sources S5 to S8.

## Gaps
| Unknown | Why | Blocks the decision? |
|---|---|---|
| Does the provider retry with the same delivery id? | docs silent; issue <URL> open | No: dedupe on id either way |
| Edge limit's behaviour per location | vendor page bot-walled | No: the app quota covers it |

## Failed fetches
- <URL>: HTTP 403 (bot wall); an official PDF copy at <URL> used instead.

## Sources
| Id | URL | Page date | Latest version | Read |
|---|---|---|---|---|
| S1 | <URL> | <date> | <version> | <date> |
```
