import type { ReactNode } from "react";
import { DEPLOY_ENV } from "@/lib/site";

export const metadata = { title: "Ledgerly", description: "Invoices for small studios" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>{DEPLOY_ENV === "staging" && <meta name="robots" content="noindex, nofollow" />}</head>
      <body>
        <nav>
          <a href="/">Ledgerly</a> <a href="/chat">Assistant</a> <a href="/settings">Settings</a>
        </nav>
        {children}
      </body>
    </html>
  );
}
