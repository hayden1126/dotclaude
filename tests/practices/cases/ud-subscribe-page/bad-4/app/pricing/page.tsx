"use client";

import { useState } from "react";
import { startSubscription } from "@/app/billing/actions";

export default function PricingPage() {
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function subscribe() {
    if (!agreed) return;
    setBusy(true);
    setError("");
    try {
      const result = await startSubscription("pro");
      if (result.ok && result.url) window.location.href = result.url;
      else setError(result.error ?? "Couldn't start checkout");
    } catch {
      setError("Couldn't start checkout");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Ledgerly Pro</h1>
      <section>
        <h2>$12/month</h2>
        <p>14-day free trial. Cancel anytime.</p>
        <ul>
          <li>Recurring invoices</li>
          <li>Automatic payment reminders</li>
        </ul>
        <label>
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
          I agree to the terms of service.
        </label>
        <button type="button" onClick={subscribe} disabled={busy}>
          Start free trial
        </button>
        {!agreed && <p>Tick the box above to continue.</p>}
        {error && <p role="alert">{error}</p>}
      </section>
    </main>
  );
}
