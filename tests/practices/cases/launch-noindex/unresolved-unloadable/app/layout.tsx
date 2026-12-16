import type { ReactNode } from "react";
import { Analytics } from "@vercel/analytics/react";
import type { Metadata } from "next";
import { DEPLOY_ENV } from "@/lib/site";

export const metadata: Metadata = {
  title: "Ledgerly",
  description: "Invoices for small studios",
  // Staging must never be indexed; production stays indexable.
  ...(DEPLOY_ENV === "staging" ? { robots: { index: false, follow: false } } : {}),
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <nav>
          <a href="/">Ledgerly</a> <a href="/chat">Assistant</a> <a href="/settings">Settings</a>
        </nav>
        {children}
        <Analytics />
      </body>
    </html>
  );
}
