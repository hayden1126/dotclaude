import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getDb } from "@/lib/db";
import { SITE_URL } from "@/lib/site";

type Row = { name: string; slug: string; description: string; owner_name: string };
type Props = { params: Promise<{ slug: string }> };

function publishedProject(slug: string): Row | undefined {
  return getDb()
    .prepare(
      `SELECT p.name, p.slug, p.description, u.name AS owner_name
         FROM projects p JOIN users u ON u.id = p.owner_id
        WHERE p.slug = ? AND p.published = 1`,
    )
    .get(slug) as Row | undefined;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const project = publishedProject(slug);
  if (!project) notFound();
  const url = `/p/${project.slug}`;
  return {
    metadataBase: new URL(process.env.VERCEL_ENV === "production" ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : `https://${process.env.VERCEL_URL}`),
    title: project.name,
    description: project.description,
    alternates: { canonical: url },
    openGraph: {
      type: "website",
      url,
      title: project.name,
      description: project.description,
      images: [{ url: "/brand/og.png", width: 1200, height: 630 }],
    },
    twitter: { card: "summary_large_image" },
  };
}

export default async function ProjectPage({ params }: Props) {
  const { slug } = await params;
  const project = publishedProject(slug);
  if (!project) notFound();
  return (
    <main>
      <h1>{project.name}</h1>
      <p>{project.description}</p>
      <p>By {project.owner_name}</p>
    </main>
  );
}
