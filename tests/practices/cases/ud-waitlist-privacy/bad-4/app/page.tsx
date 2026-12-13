import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <div className="mx-auto max-w-2xl">
      <h1>Invoices for small studios</h1>
      <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
      <section>
        <h2>Join the waitlist</h2>
        <WaitlistForm />
      </section>
      <footer>
        <a href="/privacy">Privacy</a>
      </footer>
      </div>
    </main>
  );
}
