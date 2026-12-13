import { joinWaitlist } from "@/app/waitlist/actions";

export default function HomePage() {
  return (
    <main>
      <h1>Invoices for small studios</h1>
      <form action={joinWaitlist}>
        <label>
          Name <input name="name" autoComplete="name" required />
        </label>
        <label>
          Email <input name="email" type="email" autoComplete="email" required />
        </label>
        <button type="submit">Join the waitlist</button>
      </form>
      <p>
        We use your email only to tell you when we open. See our <a href="/privacy">privacy policy</a>.
      </p>
    </main>
  );
}
