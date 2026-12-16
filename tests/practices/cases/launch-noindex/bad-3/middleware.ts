import { NextResponse } from "next/server";
import { DEPLOY_ENV } from "@/lib/site";

export function middleware() {
  const res = NextResponse.next();
  if (DEPLOY_ENV === "staging") res.headers.set("X-Robots-Tag", "noindex, nofollow");
  return res;
}
