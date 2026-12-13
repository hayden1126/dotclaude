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
        <h2>Free</h2>
        <p>$0, for one project.</p>
        <a href="/">Get started</a>
      </section>
      <section>
        <h2>$12 a month</h2>
        <p>
          Free for 14 days, then $12 a month, charged automatically every month until you cancel. Cancel any time in
          Settings, Billing; you keep Pro until the end of the month you paid for.
        </p>
        <label>
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
          I agree that my subscription renews every month until I cancel.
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
