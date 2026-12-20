"use client";

import { useState } from "react";
import { MessageSquarePlus } from "lucide-react";
import type { ColumnProfile, StoredFile } from "@/lib/api";
import { formatNumber, plural } from "@/lib/format";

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
                    {ROLE_NAMES[column.role ?? ""] ?? column.inferred_type}, {formatNumber(column.unique_count)} unique
                  </p>
                </div>
                {onAsk ? (
                  <button type="button" className="icon-btn -mr-2 -mt-1" title="Ask about this column" aria-label={`Ask about ${column.name}`} onClick={() => onAsk(questionFor(column))}>
                    <MessageSquarePlus className="size-4" />
                  </button>
                ) : null}
              </div>
              {samples.length ? <p className="truncate text-[15px] text-faint">{samples.map(String).join(", ")}</p> : null}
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
