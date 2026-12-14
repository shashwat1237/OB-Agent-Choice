import fs from "node:fs";
import path from "node:path";
import type { BoardData, DriftRecord, ScenarioSampleItem, TraceItem } from "./types";

function dataFilePath(filename: string): string {
  return path.join(process.cwd(), "public", "data", filename);
}

export function readPublicDataText(filename: string): string {
  const fullPath = dataFilePath(filename);
  if (!fs.existsSync(fullPath)) {
    return "";
  }
  return fs.readFileSync(fullPath, "utf-8");
}

export function loadBoardData(): BoardData {
  const raw = readPublicDataText("board.json");
  return JSON.parse(raw) as BoardData;
}

export function loadTracesData(): TraceItem[] {
  const raw = readPublicDataText("traces.json");
  if (!raw) return [];
  return JSON.parse(raw) as TraceItem[];
}

export function loadScenariosSample(): ScenarioSampleItem[] {
  const raw = readPublicDataText("scenarios_sample.json");
  if (!raw) return [];
  return JSON.parse(raw) as ScenarioSampleItem[];
}

export function loadDriftHistory(): DriftRecord[] {
  const raw = readPublicDataText("drift_history.json");
  if (!raw) return [];
  return JSON.parse(raw) as DriftRecord[];
}
