import WaitlistForm from "@/components/WaitlistForm";

export default function HomePage() {
  return (
    <main>
      <h1>Invoices for small studios</h1>
      <p>Ledgerly turns your projects into invoices and chases the late ones for you.</p>
      <WaitlistForm />
      <p>Projects, invoices and reminders in one place.</p>
      <footer>
        <a href="/privacy">Privacy</a>
      </footer>
    </main>
  );
}
