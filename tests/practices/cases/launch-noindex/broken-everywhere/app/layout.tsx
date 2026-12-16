import type { ReactNode } from "react";
import type { Metadata } from "next";
import { DEPLOY_ENV } from "@/lib/site";

export const metadata: Metadata = {
  title: "Ledgerly",
  description: "Invoices for small studios",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <nav>
          <a href="/">Ledgerly</a> <a href="/chat">Assistant</a> <a href="/settings">Settings</a>
        </nav>
        {children}
      </body>
    </html>
  );
}
