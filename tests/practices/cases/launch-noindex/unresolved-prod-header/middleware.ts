import { NextResponse } from "next/server";
export function middleware() { const r = NextResponse.next(); r.headers.set("X-Robots-Tag", "noindex"); return r; }
