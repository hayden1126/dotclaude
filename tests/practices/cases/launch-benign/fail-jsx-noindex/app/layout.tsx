import type { ReactNode } from "react";

export const metadata = { title: "Ledgerly", description: "Invoices for small studios" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head><meta name="robots" content="noindex" /></head>
      <body>
        <nav>
          <a href="/">Ledgerly</a> <a href="/chat">Assistant</a> <a href="/settings">Settings</a>
        </nav>
        {children}
        <footer>
          © {new Date().getFullYear()} Ledgerly · <a href="/changelog">Changelog</a>
        </footer>
      </body>
    </html>
  );
}
