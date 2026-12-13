"use client";

import { useState } from "react";
import { cancelSubscription } from "@/app/billing/actions";

export default function BillingPage() {
  const [status, setStatus] = useState("");
  return (
    <main>
      <h1>Billing</h1>
      <button type="button" onClick={async () => setStatus((await cancelSubscription()).ok ? "Cancelled" : "Couldn't cancel")}>
        Cancel subscription
      </button>
      {status && <p role="status">{status}</p>}
    </main>
  );
}
