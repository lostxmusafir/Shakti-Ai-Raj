"use client";

import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import type { Row } from "@/lib/answer";
import { cn } from "@/lib/cn";
import { columnDecimals, formatNumber, formatValue, isLabelColumn, isNumericValue, plural, toNumber } from "@/lib/format";

const PAGE = 25;

function compare(a: unknown, b: unknown): number {
  if (isNumericValue(a) && isNumericValue(b)) return toNumber(a) - toNumber(b);
  return String(a).localeCompare(String(b), undefined, { numeric: true });
}

const isEmpty = (value: unknown) => value === null || value === undefined || value === "";

export function DataTable({ columns, rows, total }: { columns: { key: string; label: string }[]; rows: Row[]; /** All matches, when only the first ones were sent. */ total?: number }) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: string; down: boolean } | null>(null);
  const [page, setPage] = useState(0);

  const numeric = useMemo(
    () =>
      new Map(
        columns
          .filter(({ key }) => {
            const filled = rows.filter((row) => !isEmpty(row[key]));
            return filled.length > 0 && filled.every((row) => isNumericValue(row[key]));
          })
          .map(({ key }) => [key, columnDecimals(rows.map((row) => row[key]))]),
      ),
    [columns, rows],
  );

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const found = needle
      ? rows.filter((row) => columns.some(({ key }) => String(row[key] ?? "").toLowerCase().includes(needle)))
      : rows;
    if (!sort) return found;
    return [...found].sort((a, b) => {
      // Empty cells stay at the bottom in both directions.
      const gap = Number(isEmpty(a[sort.key])) - Number(isEmpty(b[sort.key]));
      return gap || compare(a[sort.key], b[sort.key]) * (sort.down ? -1 : 1);
    });
  }, [rows, columns, query, sort]);

  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const current = Math.min(page, pages - 1);
  const visible = shown.slice(current * PAGE, (current + 1) * PAGE);

  return (
    <div>
      {rows.length > 10 ? (
        <div className="border-b border-rule p-2.5">
          <input
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPage(0);
            }}
            placeholder="Filter these rows"
            aria-label="Filter these rows"
            className="field h-9 max-w-xs"
          />
        </div>
      ) : null}
      <div className="max-h-[32rem] overflow-auto" tabIndex={0} role="region" aria-label="Result rows">
        <table className="w-full border-separate border-spacing-0 text-[15px]">
          <thead>
            <tr>
              {columns.map(({ key, label }) => {
                const active = sort?.key === key;
                return (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={active ? (sort.down ? "descending" : "ascending") : "none"}
                    className={cn("sticky top-0 z-[1] whitespace-nowrap border-b border-rule bg-sheet p-0", numeric.has(key) ? "text-right" : "text-left")}
                  >
                    <button
                      type="button"
                      onClick={() => setSort(active && !sort.down ? null : { key, down: !active })}
                      className="inline-flex items-center gap-1 px-4 py-2 font-medium text-soft hover:text-ink"
                    >
                      {label}
                      {active ? sort.down ? <ArrowDown className="size-3.5" /> : <ArrowUp className="size-3.5" /> : null}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="banded">
            {visible.map((row, index) => (
              <tr key={current * PAGE + index}>
                {columns.map(({ key }) => {
                  const cell = formatValue(row[key], key);
                  return (
                    <td
                      key={key}
                      className={cn("figure max-w-[26rem] px-4 py-1.5 align-top", numeric.has(key) ? "whitespace-nowrap text-right" : cell.text.length <= 24 ? "whitespace-nowrap" : "min-w-[12rem] break-words", cell.empty && "text-faint")}
                    >
                      {numeric.has(key) && !cell.empty && !isLabelColumn(key) ? formatNumber(toNumber(row[key]), numeric.get(key)) : cell.text}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 ? <p className="p-4 text-soft">No rows contain “{query.trim()}”.</p> : null}
      </div>
      <div className="flex min-h-11 items-center justify-between gap-3 border-t border-rule px-4 text-[15px] text-soft">
        <span className="figure">
          {shown.length > PAGE
            ? `${formatNumber(current * PAGE + 1)} to ${formatNumber(Math.min((current + 1) * PAGE, shown.length))} of ${plural(shown.length, "row")}`
            : plural(shown.length, "row")}
          {total && total > rows.length ? `. Only the first ${formatNumber(rows.length)} of ${formatNumber(total)} are listed here.` : ""}
        </span>
        {pages > 1 ? (
          <span className="flex">
            <button type="button" className="icon-btn" aria-label="Previous rows" disabled={current === 0} onClick={() => setPage(current - 1)}>
              <ChevronLeft className="size-4" />
            </button>
            <button type="button" className="icon-btn" aria-label="Next rows" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
              <ChevronRight className="size-4" />
            </button>
          </span>
        ) : null}
      </div>
    </div>
  );
}
