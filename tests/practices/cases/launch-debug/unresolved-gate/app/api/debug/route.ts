import { NextResponse } from "next/server";
export async function GET() {
  if (process.env.NODE_ENV === "production" && process.env.ENABLE_DEBUG !== "1")
    return NextResponse.json({ error: "disabled" }, { status: 403 });
  return NextResponse.json({ nodeEnv: process.env.NODE_ENV });
}
