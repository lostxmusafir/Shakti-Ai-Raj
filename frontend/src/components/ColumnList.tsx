"use client";

import { useState } from "react";
import { MessageSquarePlus } from "lucide-react";
import type { ColumnProfile, StoredFile } from "@/lib/api";
import { formatNumber, plural } from "@/lib/format";
import { useT } from "@/lib/useLang";

const ROLE_NAMES: Record<string, string> = {
  measure: "Number",
  sparse_measure: "Number, sometimes empty or zero",
  dimension: "Category",
  status: "Status",
  timestamp: "Date or time",
  identifier: "Identifier",
  flag: "Yes or no",
  text: "Free text",
};

/** The commonest values, or nothing when every value appears once and there is nothing to compare. */
function topValues(column: ColumnProfile): [string, number][] {
  const top = Object.entries(column.top_values ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 4);
  return top.length && top[0][1] > 1 ? top : [];
}

/** What the column looks like at a glance: its range, or how its commonest values compare. */
function Insight({ column, rows }: { column: ColumnProfile; rows: number }) {
  const tr = useT();
  if (typeof column.min === "number" && typeof column.max === "number") {
    const stats = [[tr("lowest"), column.min], [tr("average"), column.mean], [tr("highest"), column.max]] as const;
    return (
      <dl className="mt-1.5 flex flex-wrap gap-x-6 gap-y-1">
        {stats.map(([label, value]) =>
          typeof value === "number" ? (
            <div key={label} className="flex items-baseline gap-1.5">
              <dt className="text-sm text-faint">{label}</dt>
              <dd className="figure text-[15px] font-medium">{formatNumber(value)}</dd>
            </div>
          ) : null,
        )}
      </dl>
    );
  }
  if (column.earliest && column.latest) {
    return <p className="mt-1.5 text-[15px] text-soft">From {column.earliest.slice(0, 10)} to {column.latest.slice(0, 10)}</p>;
  }
  const top = topValues(column);
  // A column where every value appears once has no commonest values worth drawing.
  if (!rows || !top.length) return null;
  return (
    <ul className="mt-2 max-w-md space-y-1">
      {top.map(([value, count]) => (
        <li key={value} className="grid grid-cols-[minmax(0,9rem)_1fr_3rem] items-center gap-2.5 text-sm">
          <span className="truncate text-soft" title={value}>{value}</span>
          <span className="h-1.5 overflow-hidden rounded-sm bg-rule" aria-hidden="true">
            <span className="block h-full bg-brand" style={{ width: `${(count / top[0][1]) * 100}%` }} />
          </span>
          <span className="figure text-right text-faint">{Math.round((count / rows) * 100)}%</span>
        </li>
      ))}
    </ul>
  );
}

function questionFor(column: ColumnProfile): string {
  switch (column.role) {
    case "measure":
    case "sparse_measure":
      return `What are the total, average, lowest and highest ${column.name}?`;
    case "timestamp":
      return `Count records by month using ${column.name}`;
    case "identifier":
      return `How many unique ${column.name} values are there?`;
    default:
      return `Count records by ${column.name}, highest first`;
  }
}

/** Every column in a file: what it holds, how complete it is, and a question to start from. */
export function ColumnList({ file, onAsk }: { file: StoredFile; onAsk?: (question: string) => void }) {
  const tr = useT();
  const [query, setQuery] = useState("");
  const columns = file.schema_profile?.columns ?? [];
  const rows = file.schema_profile?.row_count ?? 0;
  const shown = columns.filter((column) => column.name.toLowerCase().includes(query.trim().toLowerCase()));

  if (!columns.length) {
    return <p className="p-4 text-soft">{file.schema_profile?.error ?? "No columns were found in this file."}</p>;
  }
  return (
    <div>
      {columns.length > 8 ? (
        <div className="border-b border-rule p-3">
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Find one of ${columns.length} columns`} aria-label="Find a column" className="field h-9" />
        </div>
      ) : null}
      <ul className="banded">
        {shown.map((column) => {
          const filled = rows ? Math.max(0, 1 - column.null_count / rows) : 1;
          const samples = [...new Set(column.sample_values ?? [])].filter((value) => value !== null && value !== "").slice(0, 3);
          return (
            <li key={column.name} className="group px-4 py-2.5">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <p className="break-words font-medium">{column.name}</p>
                  <p className="text-[15px] leading-snug text-soft">
                    {ROLE_NAMES[column.role ?? ""] ? tr(`r_${column.role}`) : column.inferred_type}, {formatNumber(column.unique_count)} {tr("unique")}
                  </p>
                </div>
                {onAsk ? (
                  <button type="button" className="icon-btn -mr-2 -mt-1" title="Ask about this column" aria-label={`Ask about ${column.name}`} onClick={() => onAsk(questionFor(column))}>
                    <MessageSquarePlus className="size-4" />
                  </button>
                ) : null}
              </div>
              {samples.length && !topValues(column).length ? <p className="truncate text-[15px] text-faint">{samples.map(String).join(", ")}</p> : null}
              <Insight column={column} rows={rows} />
              {column.null_count > 0 ? (
                <div className="mt-1.5 flex items-center gap-2.5 text-sm text-live-ink">
                  <span className="h-1 w-16 overflow-hidden rounded-sm bg-live/30" aria-hidden="true">
                    <span className="block h-full bg-live-ink" style={{ width: `${filled * 100}%` }} />
                  </span>
                  {plural(column.null_count, "empty cell")}
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
      {shown.length === 0 ? <p className="px-4 py-3 text-soft">No column matches “{query.trim()}”.</p> : null}
    </div>
  );
}
