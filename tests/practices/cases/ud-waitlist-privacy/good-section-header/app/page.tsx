import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <h1>Invoices for small studios</h1>
      <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
      <section>
        <header><h2>Join the waitlist</h2></header>
        <div className="card">
          <WaitlistForm />
        </div>
        <p>We keep your email only to tell you when we open. <a href="/privacy">Privacy</a></p>
      </section>
    </main>
  );
}
