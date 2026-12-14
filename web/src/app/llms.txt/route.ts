import { NextResponse } from "next/server";
import { readPublicDataText } from "@/lib/data";

export async function GET() {
  const txt = readPublicDataText("llms.txt");
  return new NextResponse(txt || "# OB-Agent-Choice\n", {
    status: 200,
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "public, s-maxage=3600",
      "Access-Control-Allow-Origin": "*",
      "X-Robots-Tag": "llms-txt",
    },
  });
}
