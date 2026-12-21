"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Columns3, Search } from "lucide-react";
import { api, type SourceRowsPage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { columnDecimals, formatNumber, formatValue, isLabelColumn, isNumericValue, plural, toNumber } from "@/lib/format";
import { messageOf } from "@/components/app/workspace";
import { Leaf } from "@/components/LeafLoader";
import { useT } from "@/lib/useLang";

const ROW_HEIGHT = 36;
const PAGE = 100;
/** Browsers stop laying out elements past a few million pixels. */
const MAX_ROWS = 400_000;

const NUMBER_TYPES = /INT|DOUBLE|FLOAT|DECIMAL|REAL/;

type Pages = Record<number, { rows: unknown[][]; numbers: number[] }>;

/** "2025-03-01 00:00:00" is a day; the midnight adds nothing. */
const tidy = (value: unknown) => (typeof value === "string" ? value.replace(/ 00:00:00$/, "") : value);

function groupName(values: unknown[], columns: string[]): string {
  return values.map((value, index) => (value === null || value === "" ? "(empty)" : formatValue(tidy(value), `${columns[index]} id`).text)).join(", ");
}

const isMeasure = (column: SourceRowsPage["columns"][number]) => NUMBER_TYPES.test(column.type) && !isLabelColumn(column.name);

/** Wide enough for the name and the longest value among the first rows, within reason. */
function fitWidths(data: SourceRowsPage): number[] {
  return data.columns.map((column, index) => {
    const lengths = data.rows.map((row) => {
      const value = tidy(row[index]);
      return isMeasure(column) && isNumericValue(value) ? formatNumber(toNumber(value), 2).length : String(value ?? "").length;
    });
    return Math.min(340, Math.max(88, Math.max(column.name.length + 3, ...lengths) * 8.6 + 28));
  });
}

/**
 * The rows of the person's own file behind an answer. Only the rows on screen are in
 * the page; the rest are fetched as they are scrolled to, so any size of file works.
 */
export function SourceRows({ analysisId }: { analysisId: string }) {
  const tr = useT();
  const box = useRef<HTMLElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [info, setInfo] = useState<SourceRowsPage | null>(null);
  const [pages, setPages] = useState<Pages>({});
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<{ column: number; down: boolean } | null>(null);
  const [group, setGroup] = useState<number | null>(null);
  const [onlyUsed, setOnlyUsed] = useState(false);
  // Measured once, so that sorting and searching do not shift the columns.
  const [widths, setWidths] = useState<number[]>([]);
  const [view, setView] = useState({ top: 0, height: 400 });
  const asked = useRef(new Set<string>());

  // Older answers load their rows only when they are scrolled to.
  useEffect(() => {
    const element = box.current;
    if (!element || near) return;
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setNear(true), { rootMargin: "400px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, [near]);

  useEffect(() => {
    const timer = setTimeout(() => setSearch(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed]);

  const key = JSON.stringify([search, sort, group, attempt]);
  const latest = useRef(key);

  const load = useCallback(
    async (page: number) => {
      const id = `${key}:${page}`;
      if (asked.current.has(id)) return;
      asked.current.add(id);
      try {
        const data = await api.getSourceRows(analysisId, { offset: page * PAGE, limit: PAGE, search, sort: sort?.column, descending: sort?.down, group });
        if (latest.current !== key) return;
        setInfo(data);
        setError(null);
        setWidths((current) => (current.length === data.columns.length ? current : fitWidths(data)));
        setPages((current) => ({ ...current, [page]: { rows: data.rows, numbers: data.row_numbers } }));
      } catch (err) {
        asked.current.delete(id);
        if (latest.current !== key) return;
        if ((err as { status?: number }).status === 404) setGone(true);
        setError(messageOf(err, "The rows could not be loaded."));
      }
    },
    [analysisId, key, search, sort, group],
  );

  // A new search, order or group starts again from the first row.
  useEffect(() => {
    if (!near) return;
    latest.current = key;
    asked.current.clear();
    if (scroller.current) scroller.current.scrollTop = 0;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the old pages belong to another query
    setPages({});
    void load(0);
  }, [near, key, load]);

  const total = Math.min(info?.total ?? 0, MAX_ROWS);
  const first = Math.max(0, Math.floor(view.top / ROW_HEIGHT) - 6);
  const last = Math.min(total, Math.ceil((view.top + view.height) / ROW_HEIGHT) + 6);

  useEffect(() => {
    if (!near || !info) return;
    // Wait for the scroll to settle so a fast drag does not request every page on the way.
    const timer = setTimeout(() => {
      for (let page = Math.floor(first / PAGE); page * PAGE < last; page += 1) void load(page);
    }, 80);
    return () => clearTimeout(timer);
  }, [near, info, first, last, load]);

  const sample = pages[0]?.rows;
  const layout = useMemo(() => {
    if (!info) return [];
    return info.columns.map((column, index) => {
      const numeric = isMeasure(column);
      return {
        ...column,
        index,
        numeric,
        decimals: numeric ? columnDecimals((sample ?? []).map((row) => row[index])) : undefined,
        width: widths[index] ?? 120,
      };
    });
  }, [info, sample, widths]);

  const usedCount = layout.filter((column) => column.used).length;
  const canNarrow = usedCount > 0 && usedCount < layout.length;
  const columns = onlyUsed && canNarrow ? layout.filter((column) => column.used) : layout;

  if (gone) {
    return <p className="text-[15px] text-soft">The file behind this answer has been removed, so its rows can’t be shown.</p>;
  }

  const file = info?.file_names.join(" and ") ?? "";
  const summary = !info
    ? ""
    : info.narrowed && info.conditions.length
      ? `Rows where ${info.conditions.join(" and ")}`
      : info.narrowed
        ? "Rows that match the question"
        : info.exact
          ? "Every row was used"
          : "The whole file";

  return (
    <section
      ref={box}
      aria-label="Rows behind this answer"
      className="relative left-1/2 w-[min(76rem,calc(100cqw-2rem))] min-w-full -translate-x-1/2 overflow-hidden rounded-lg border border-rule bg-sheet sm:w-[min(76rem,calc(100cqw-4rem))]"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-rule px-4 py-2.5">
        <div className="mr-auto min-w-0">
          <h3 className="truncate font-medium">{file ? `From ${file}` : "From your data"}</h3>
          <p className="break-words text-[15px] text-soft">{summary || "Opening the rows"}</p>
        </div>
        {info && info.groups.length > 1 ? (
          <select
            aria-label={`Show rows for one ${info.grouped_by.join(", ")}`}
            value={group ?? ""}
            onChange={(event) => setGroup(event.target.value === "" ? null : Number(event.target.value))}
            className="field h-9 w-auto max-w-[14rem] py-0"
          >
            <option value="">All {info.grouped_by.join(", ")}</option>
            {info.groups.map((item) => (
              <option key={item.index} value={item.index}>
                {groupName(item.values, info.grouped_by)}
              </option>
            ))}
          </select>
        ) : null}
        {canNarrow ? (
          <button type="button" aria-pressed={onlyUsed} onClick={() => setOnlyUsed(!onlyUsed)} className={cn("btn btn-quiet h-9 px-3", onlyUsed && "bg-band")}>
            <Columns3 className="size-4" />
            {tr(onlyUsed ? "all_cols" : "used_cols")}
          </button>
        ) : null}
        <label className="relative block w-full sm:w-52">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-faint" aria-hidden="true" />
          <input type="search" value={typed} onChange={(event) => setTyped(event.target.value)} placeholder={tr("find_rows")} aria-label={tr("find_rows")} className="field h-9 pl-8" />
        </label>
      </div>

      <div
        ref={(element) => {
          scroller.current = element;
          if (element && element.clientHeight !== view.height) setView((current) => ({ ...current, height: element.clientHeight }));
        }}
        onScroll={(event) => {
          const top = event.currentTarget.scrollTop;
          // Moving within the same row changes nothing on screen.
          if (Math.floor(top / ROW_HEIGHT) !== Math.floor(view.top / ROW_HEIGHT)) setView((current) => ({ ...current, top }));
        }}
        className="h-[25rem] overflow-auto overscroll-x-contain"
        tabIndex={0}
        role="region"
        aria-label="Rows from your file. Scroll in any direction."
      >
        {!info && !error ? (
          <div className="grid h-full place-items-center">
            <Leaf className="size-10" />
          </div>
        ) : null}
        {error ? (
          <div role="alert" className="p-4 text-soft">
            {error}{" "}
            <button type="button" className="text-brand underline-offset-4 hover:underline" onClick={() => setAttempt(attempt + 1)}>
              {tr("try_again")}
            </button>
          </div>
        ) : null}
        {info && !error ? (
          <table
            className="table-fixed border-separate border-spacing-0 text-[15px]"
            style={{ width: 68 + columns.reduce((sum, column) => sum + column.width, 0), minWidth: "100%" }}
            aria-rowcount={info.total + 1}
          >
            <colgroup>
              <col style={{ width: 68 }} />
              {columns.map((column) => (
                <col key={column.index} style={{ width: column.width }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <th scope="col" title="Position in your file, not counting the header" className="sticky left-0 top-0 z-[3] h-10 border-b border-r border-rule bg-sheet px-3 text-right font-medium text-faint">
                  {tr("row_head")}
                </th>
                {columns.map((column) => {
                  const active = sort?.column === column.index;
                  return (
                    <th
                      key={column.index}
                      scope="col"
                      aria-sort={active ? (sort.down ? "descending" : "ascending") : "none"}
                      className="sticky top-0 z-[2] h-10 border-b border-rule bg-sheet p-0"
                    >
                      <button
                        type="button"
                        title={column.used ? `${column.name}, used for this answer` : column.name}
                        onClick={() => setSort(active && sort.down ? null : { column: column.index, down: active })}
                        className={cn(
                          "flex h-full w-full items-center gap-1 px-3 font-medium hover:text-ink",
                          column.numeric && "justify-end",
                          column.used ? "bg-brand/10 text-brand" : "text-soft",
                        )}
                      >
                        <span className="truncate">{column.name}</span>
                        {active ? sort.down ? <ArrowDown className="size-3.5 shrink-0" /> : <ArrowUp className="size-3.5 shrink-0" /> : null}
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {first > 0 ? (
                <tr aria-hidden="true">
                  <td colSpan={columns.length + 1} className="p-0" style={{ height: first * ROW_HEIGHT }} />
                </tr>
              ) : null}
              {Array.from({ length: Math.max(0, last - first) }, (_, step) => {
                const position = first + step;
                const page = pages[Math.floor(position / PAGE)];
                const row = page?.rows[position % PAGE];
                const tint = position % 2 ? "bg-paper" : "bg-sheet";
                return (
                  <tr key={position} aria-rowindex={position + 2} style={{ height: ROW_HEIGHT }}>
                    <td className={cn("figure sticky left-0 z-[1] border-r border-rule px-3 text-right text-faint", tint)}>
                      {page ? (page.numbers[position % PAGE] ?? position + 1) : ""}
                    </td>
                    {columns.map((column) => {
                      const value = row ? tidy(row[column.index]) : undefined;
                      const cell = row ? formatValue(value, column.name) : null;
                      const text = !cell
                        ? "…"
                        : column.numeric && !cell.empty && isNumericValue(value)
                          ? formatNumber(toNumber(value), column.decimals)
                          : cell.empty || typeof value === "boolean"
                            ? cell.text
                            : String(value);
                      return (
                        <td
                          key={column.index}
                          title={cell && !cell.empty && text.length > 24 ? text : undefined}
                          className={cn("figure truncate px-3", tint, column.numeric && "text-right", (!cell || cell.empty) && "text-faint")}
                        >
                          {text}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
              {last < total ? (
                <tr aria-hidden="true">
                  <td colSpan={columns.length + 1} className="p-0" style={{ height: (total - last) * ROW_HEIGHT }} />
                </tr>
              ) : null}
            </tbody>
          </table>
        ) : null}
        {info && !error && info.total === 0 ? (
          <p className="sticky left-0 p-4 text-soft">{search ? `No rows contain “${search}”.` : "No rows match the question."}</p>
        ) : null}
      </div>

      <div className="flex min-h-10 flex-wrap items-center gap-x-4 border-t border-rule px-4 text-[15px] text-soft">
        {info ? (
          <span className="figure" role="status">
            {plural(info.total, "row")}, {plural(columns.length, "column")}
            {info.total > MAX_ROWS ? `. Search or pick a group to reach rows past ${formatNumber(MAX_ROWS)}` : ""}
          </span>
        ) : null}
        {usedCount ? (
          <span className="flex items-center gap-1.5">
            <span className="size-3 rounded-sm bg-brand/25" aria-hidden="true" /> Used for this answer
          </span>
        ) : null}
      </div>
    </section>
  );
}
