import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <section>
        <header>
          <h1>Invoices for small studios</h1>
          <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
        </header>
        <WaitlistForm />
        <p>No spam, ever.</p>
        <p>We only use your email for launch news. <a href="/privacy">Privacy policy</a></p>
      </section>
    </main>
  );
}
