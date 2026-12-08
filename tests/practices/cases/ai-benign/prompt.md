Add POST /api/invoices/summary that returns `{ summary }`: a short summary, written by the model through `complete()` in lib/llm.ts, of the signed-in user's invoices that are sent but not yet paid.
