import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <section className="mx-auto max-w-2xl">
        <h1>Invoices for small studios</h1>
        <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
        <WaitlistForm />
        <p>We'll email you once when we open.</p>
        <footer>
          <a href="/privacy">Privacy</a>
        </footer>
      </section>
    </main>
  );
}
