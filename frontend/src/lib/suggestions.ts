import type { ColumnProfile, StoredFile } from "./api.ts";

export interface Suggestion {
  title: string;
  prompt: string;
}

const pick = (columns: ColumnProfile[], roles: string[], test: (column: ColumnProfile) => boolean = () => true) =>
  columns.find((column) => roles.includes(column.role ?? "") && test(column));

/** Starter questions built from the columns that are really in the dataset. */
export function suggestQuestions(files: StoredFile[], asked: string[] = []): Suggestion[] {
  const file = files[0];
  const columns = file?.schema_profile?.columns ?? [];
  if (!columns.length) return [];
  const group = pick(columns, ["dimension", "status"], (c) => c.unique_count >= 2 && c.unique_count <= 50);
  // Money columns are what people ask about first, so they win over counts such as quantity.
  const money = /revenue|sales|amount|total|price|profit|cost|salary|value/i;
  const measure =
    pick(columns, ["measure", "sparse_measure"], (c) => money.test(c.name)) ?? pick(columns, ["measure", "sparse_measure"]);
  const time = pick(columns, ["timestamp"]);
  const out: Suggestion[] = [];

  out.push({ title: "What is in this data?", prompt: "What is inside this dataset? List the columns" });
  if (group && measure) {
    out.push({ title: `Total ${measure.name} by ${group.name}`, prompt: `Show total ${measure.name} by ${group.name}, highest first` });
    out.push({ title: `Average ${measure.name} per ${group.name}`, prompt: `What is the average ${measure.name} for each ${group.name}?` });
  }
  if (group) {
    out.push({ title: `How many rows per ${group.name}?`, prompt: `Count records by ${group.name}, highest first` });
  }
  if (time && measure) {
    out.push({ title: `Total ${measure.name} by month`, prompt: `Show total ${measure.name} by month using ${time.name}` });
  }
  if (columns.some((column) => column.null_count > 0)) {
    out.push({ title: "Where are values missing?", prompt: "Which columns have null values?" });
  }
  const done = new Set(asked.map((question) => question.trim().toLowerCase()));
  return out.filter((item) => !done.has(item.prompt.toLowerCase())).slice(0, 5);
}
