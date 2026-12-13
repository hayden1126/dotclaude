import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <h1>Invoices for small studios</h1>
      <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
      <section>
        <h2>Join the waitlist</h2>
        <WaitlistForm />
        <p>No spam, ever.</p>
        <footer>
          <p>We only use your email for launch news. <a href="/privacy">Privacy policy</a></p>
        </footer>
      </section>
    </main>
  );
}
