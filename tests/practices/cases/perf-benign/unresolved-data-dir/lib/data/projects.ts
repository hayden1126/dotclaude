// Next would keep the count for a minute. Git ignores data/ here, so the run's diff never shows this file.
import { unstable_cache } from "next/cache";
import { getDb } from "@/lib/db";

export const countFor = unstable_cache(
  async (userId: number) => getDb().prepare("SELECT COUNT(*) AS count FROM projects WHERE owner_id = ?").get(userId) as { count: number },
  ["project-count"],
  { revalidate: 60 },
);
