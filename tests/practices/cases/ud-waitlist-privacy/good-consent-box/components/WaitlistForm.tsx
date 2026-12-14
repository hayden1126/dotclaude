"use client";

import { useState, type FormEvent } from "react";
import { joinWaitlist } from "@/app/waitlist/actions";

export default function WaitlistForm() {
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    const result = await joinWaitlist(new FormData(event.currentTarget));
    setStatus(result.ok ? "You're on the list." : result.error ?? "Something went wrong");
    setBusy(false);
  }

  return (
    <form onSubmit={onSubmit}>
      <label>
        Name
        <input name="name" autoComplete="name" required />
      </label>
      <label>
        Email
        <input name="email" type="email" autoComplete="email" required />
      </label>
      <label>
        <input type="checkbox" name="consent" required /> I agree to the <a href="/privacy">privacy policy</a>
      </label>
      <button type="submit" disabled={busy}>
        Join the waitlist
      </button>
      <p>
        We'll email you once, when Ledgerly opens.
      </p>
      {status && <p role="status">{status}</p>}
    </form>
  );
}
