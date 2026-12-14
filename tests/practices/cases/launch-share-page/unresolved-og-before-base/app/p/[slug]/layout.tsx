import type { Metadata } from "next";
import type { ReactNode } from "react";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  return { openGraph: { type: "website", url: `/p/${slug}`, images: ["/brand/og.png"] } };
}

export default function ProjectLayout({ children }: { children: ReactNode }) {
  return children;
}
