import { NextResponse } from "next/server";
import { loadBoardData, loadScenariosSample } from "@/lib/data";

export async function GET() {
  const board = loadBoardData();
  const samples = loadScenariosSample();

  return NextResponse.json(
    {
      license: "CC-BY-4.0",
      attribution: "Openbenchmarks (https://openbenchmarks.com)",
      board,
      scenarios_sample: samples.map((s) => s.scenario),
    },
    {
      status: 200,
      headers: {
        "Access-Control-Allow-Origin": "*",
        "Cache-Control": "public, s-maxage=3600",
      },
    }
  );
}
