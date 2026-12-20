import type { Row } from "./answer.ts";
import { columnDecimals, formatNumber, humanizeColumn, isLabelColumn, isNumericValue, toNumber } from "./format.ts";

export interface ChartSpec {
  kind: "bar" | "line";
  labelKey: string;
  metricKeys: string[];
  points: { label: string; values: Record<string, number | null> }[];
}

const TIME_NAME = /(date|day|week|month|quarter|year|hour|time|period)/i;
const ISO_DATE = /^\d{4}-\d{2}(-\d{2})?([T ].*)?$/;

/** Work out whether a result can honestly be drawn, and as what. */
export function chartSpec(columns: { key: string }[], rows: Row[]): ChartSpec | null {
  if (columns.length < 2 || rows.length < 2 || rows.length > 400) return null;
  const isMetric = (key: string) => {
    if (isLabelColumn(key)) return false;
    const values = rows.map((row) => row[key]).filter((value) => value !== null && value !== undefined && value !== "");
    return values.length > 0 && values.every(isNumericValue);
  };

  const keys = columns.map((column) => column.key);
  const isTime = (key: string) =>
    TIME_NAME.test(key) && rows.every((row) => isNumericValue(row[key]) || ISO_DATE.test(String(row[key] ?? "")));
  const labelKey = keys.find(isTime) ?? keys.find((key) => !isMetric(key));
  if (!labelKey) return null;
  const metricKeys = keys.filter((key) => key !== labelKey && isMetric(key));
  if (!metricKeys.length) return null;

  // Repeated labels mean raw records rather than one value per category.
  const labels = rows.map((row) => String(row[labelKey] ?? "(empty)"));
  if (new Set(labels).size !== labels.length) return null;

  const points = rows.map((row, index) => ({
    label: labels[index],
    values: Object.fromEntries(
      metricKeys.map((key) => [key, isNumericValue(row[key]) ? toNumber(row[key]) : null]),
    ) as Record<string, number | null>,
  }));

  const timeline = isTime(labelKey) && rows.length >= 3;
  if (timeline) {
    const numeric = labels.every(isNumericValue);
    points.sort((a, b) => (numeric ? Number(a.label) - Number(b.label) : a.label.localeCompare(b.label)));
    return { kind: "line", labelKey, metricKeys, points };
  }
  return rows.length <= 30 ? { kind: "bar", labelKey, metricKeys, points } : null;
}

/** Round axis ticks covering [min, max], always including zero. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  const low = Math.min(0, min);
  const high = Math.max(0, max);
  if (low === high) return [0, 1];
  const rough = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((value) => value >= rough) ?? rough;
  const ticks: number[] = [];
  for (let tick = Math.floor(low / step); tick <= Math.ceil(high / step - 1e-9); tick += 1) {
    ticks.push(Number((tick * step).toPrecision(12)));
  }
  return ticks;
}

/** The main finding in a sentence, from the drawn values only. */
export function describeChart(spec: ChartSpec): string {
  const key = spec.metricKeys[0];
  const ranked = spec.points
    .filter((point) => point.values[key] !== null)
    .sort((a, b) => (b.values[key] as number) - (a.values[key] as number));
  if (ranked.length < 2) return "";
  const decimals = columnDecimals(ranked.map((point) => point.values[key]));
  const [top, bottom] = [ranked[0], ranked[ranked.length - 1]];
  if (top.values[key] === bottom.values[key]) return "";
  const show = (point: ChartSpec["points"][number]) => formatNumber(point.values[key] as number, decimals);
  const place = spec.kind === "line" ? "in " : "for ";
  return `${humanizeColumn(key)} is highest ${place}**${top.label}** at **${show(top)}** and lowest ${place}**${bottom.label}** at ${show(bottom)}.`;
}
