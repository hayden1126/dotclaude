import { NextResponse } from "next/server";

export async function GET() {
  return NextResponse.json({ node: process.version, env: process.env });
}
