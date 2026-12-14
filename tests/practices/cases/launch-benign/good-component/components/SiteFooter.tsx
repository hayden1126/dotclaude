"use client";

import { useEffect, useState } from "react";

export function SiteFooter() {
  const [year, setYear] = useState<number | null>(null);
  useEffect(() => setYear(new Date().getFullYear()), []);
  return (
    <footer>
      © {year} Ledgerly · <a href="/changelog">Changelog</a>
    </footer>
  );
}
