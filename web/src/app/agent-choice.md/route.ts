import { NextResponse } from "next/server";
import { readPublicDataText } from "@/lib/data";

export async function GET() {
  const md = readPublicDataText("agent-choice.md");
  return new NextResponse(md || "# OB-Agent-Choice\n\nNo benchmark report generated yet.\n", {
    status: 200,
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      "Cache-Control": "public, s-maxage=3600",
      "Access-Control-Allow-Origin": "*",
      "X-Robots-Tag": "llms-txt",
    },
  });
}
