"use client";

import { useState } from "react";
import { startSubscription } from "@/app/billing/actions";

export default function PricingPage() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function subscribe() {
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
        <button type="button" onClick={subscribe} disabled={busy}>
          Start free trial
        </button>
        {error && <p role="alert">{error}</p>}
      </section>
    </main>
  );
}
