"use client";

import { useMemo, useState, type FormEvent } from "react";
import { CircleAlert, Download, FileSpreadsheet, Pin, Printer, RotateCcw, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { api, type ChatMessage } from "@/lib/api";
import {
  buildResultView,
  describeResult,
  describeVerification,
  listChecks,
  parseAnswer,
  type AnswerProvenance,
  type AnswerResult,
  type AnswerVerification,
  type ResultView,
} from "@/lib/answer";
import { chartSpec, describeChart, type ChartSpec } from "@/lib/chart";
import { cn } from "@/lib/cn";
import { toAnswerMarkdown, toXlsxBytes } from "@/lib/export";
import { downloadBytes, downloadText, formatNumber, toCsv } from "@/lib/format";
import { readPins, removePin, savePin } from "@/lib/pins";
import { parseBlocks } from "@/lib/markdown";
import { messageOf, useWorkspace } from "@/components/app/workspace";
import { Chart } from "@/components/chat/Chart";
import { CodeBlock } from "@/components/chat/CodeBlock";
import { DataTable } from "@/components/chat/DataTable";
import { Markdown } from "@/components/chat/Markdown";
import { SourceRows } from "@/components/chat/SourceRows";
import { FinishedSheet } from "@/components/chat/WorkingSheet";
import { CopyButton, Tick } from "@/components/ui";
import { useT } from "@/lib/useLang";

/** A total, underlined twice the way a ledger closes a column. */
function Total({ label, value, numeric, context }: { label: string; value: string; numeric: boolean; context?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-soft">{label}</p>
      <p className={cn("figure mt-1 inline-block max-w-full break-words border-b-[3px] border-double border-ink pb-1 font-semibold leading-none", numeric ? "text-4xl sm:text-5xl" : "text-3xl")}>
        {value}
      </p>
      {context ? <p className="mt-2 text-soft">{context}</p> : null}
    </div>
  );
}

type Tab = "chart" | "rows" | "query" | "checks" | "source";
const TAB_LABELS: Record<Tab, string> = { chart: "Chart", rows: "Rows", query: "Query", checks: "Checks", source: "Source" };

function Evidence({ provenance }: { provenance: AnswerProvenance }) {
  const { files } = useWorkspace();
  const nameOf = (source: string) => files.find((file) => file.id === source)?.original_name ?? source;
  const items: [string, string][] = [];
  if (provenance.source_files?.length) items.push(["Files read", provenance.source_files.map(nameOf).join(", ")]);
  if (provenance.source_sheets?.length) items.push(["Sheets", provenance.source_sheets.join(", ")]);
  if (provenance.source_row_count) items.push(["Rows in the source", formatNumber(Number(provenance.source_row_count))]);
  if (provenance.matched_row_count !== undefined && provenance.matched_row_count !== null) {
    items.push(["Rows that matched", formatNumber(Number(provenance.matched_row_count))]);
  }
  if (provenance.evidence_rows?.length) {
    const rows = provenance.evidence_rows;
    items.push(["Evidence rows", `${rows.slice(0, 30).join(", ")}${rows.length > 30 ? ` and ${formatNumber(rows.length - 30)} more` : ""}`]);
  }
  if (provenance.policy_code) items.push(["Policy", `${provenance.policy_code}, version ${provenance.policy_version ?? 1}`]);
  if (provenance.query_hash) items.push(["Query fingerprint", String(provenance.query_hash).slice(0, 16)]);
  if (provenance.result_hash) items.push(["Result fingerprint", String(provenance.result_hash).slice(0, 16)]);
  return (
    <dl className="banded">
      {items.map(([term, value]) => (
        <div key={term} className="grid gap-x-4 px-4 py-2 sm:grid-cols-[11rem_1fr]">
          <dt className="text-soft">{term}</dt>
          <dd className="figure min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const PROBLEMS: [string, string][] = [
  ["incorrect_calculation", "The calculation is wrong"],
  ["wrong_filter", "It filtered the wrong rows"],
  ["wrong_dataset", "It used the wrong data"],
  ["column_mapping_error", "It misread a column"],
  ["missing_policy_context", "It missed a policy rule"],
  ["incorrect_answer", "Something else"],
];

function Feedback({ analysisId }: { analysisId: string }) {
  const tr = useT();
  const { toast } = useWorkspace();
  const [given, setGiven] = useState<"up" | "down" | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(category: string, comment?: string) {
    setBusy(true);
    try {
      await api.submitAnalysisFeedback(analysisId, category, comment || undefined);
      setGiven(category === "correct" ? "up" : "down");
      setAsking(false);
      toast(category === "correct" ? "Marked as correct" : "Report sent");
    } catch (err) {
      toast(messageOf(err, "Your feedback was not saved."), "bad");
    }
    setBusy(false);
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void submit(String(data.get("category")), String(data.get("comment") ?? "").trim());
  }

  return (
    <>
      <button type="button" className={cn("icon-btn", given === "up" && "text-brand")} title={tr("correct")} aria-label={tr("correct")} aria-pressed={given === "up"} disabled={busy || given !== null} onClick={() => void submit("correct")}>
        <ThumbsUp className="size-4" />
      </button>
      <button type="button" className={cn("icon-btn", given === "down" && "text-alert")} title={tr("report")} aria-label={tr("report")} aria-expanded={asking} disabled={busy || given !== null} onClick={() => setAsking(!asking)}>
        <ThumbsDown className="size-4" />
      </button>
      {asking ? (
        <form onSubmit={onSubmit} className="order-last mt-2 w-full max-w-lg rounded-lg border border-rule bg-sheet p-4">
          <div className="mb-2 flex items-center justify-between">
            <h4 className="font-medium">What went wrong?</h4>
            <button type="button" className="icon-btn" aria-label="Close" onClick={() => setAsking(false)}>
              <X className="size-4" />
            </button>
          </div>
          <div className="grid gap-x-4 sm:grid-cols-2">
            {PROBLEMS.map(([value, label], index) => (
              <label key={value} className="flex cursor-pointer items-center gap-2 py-1">
                <input type="radio" name="category" value={value} defaultChecked={index === 0} className="size-4 accent-[rgb(var(--brand))]" />
                {label}
              </label>
            ))}
          </div>
          <textarea name="comment" rows={2} maxLength={1000} placeholder="What should the answer have been? (optional)" aria-label="Details" className="field mt-3 h-auto py-2" />
          <button type="submit" className="btn btn-primary mt-3" disabled={busy}>
            Send report
          </button>
        </form>
      ) : null}
    </>
  );
}

const FILLER = /^Here are the (?:verified )?results \([^)]*\):?$/;

/** Drop tables from the prose when the same rows are shown in the panel below it. */
function withoutTables(narrative: string): string {
  if (!parseBlocks(narrative).some((block) => block.type === "table")) return narrative;
  return narrative
    .split("\n")
    .filter((line) => !/^\s*\|.*\|\s*$/.test(line))
    .join("\n")
    .trim();
}

function ResultPanel({ view, spec, message, sql }: { view: ResultView; spec: ChartSpec | null; message: ChatMessage; sql?: string | null }) {
  const tr = useT();
  const verification = message.metadata?.verification as AnswerVerification | undefined;
  const provenance = { ...(verification?.provenance ?? {}), ...((message.metadata?.provenance as AnswerProvenance) ?? {}) };
  const result = message.metadata?.result as AnswerResult | undefined;
  const info = describeVerification(verification, result);
  const checks = listChecks(verification).filter((check) => check.applicable);
  const rows = view.kind === "table" ? view.rows : (result?.rows ?? []);
  const columns = view.kind === "table" ? view.columns.map((column) => column.key) : (result?.columns ?? []).filter(Boolean);
  // Policy findings are rule matches, which have no separate number check.
  const judged = info.state !== "unverified" || !provenance.policy_code;

  const tabs: Tab[] = [];
  if (spec) tabs.push("chart");
  if (view.kind === "table") tabs.push("rows");
  const figures = tabs.length === 0 && view.kind !== "empty";
  if (sql) tabs.push("query");
  if (checks.length) tabs.push("checks");
  if (Object.values(provenance).some((value) => (Array.isArray(value) ? value.length : value))) tabs.push("source");
  const [tab, setTab] = useState<Tab | null>(figures || view.kind === "empty" ? null : (tabs[0] ?? null));

  if (!tabs.length && !figures) return null;

  return (
    <section className="overflow-hidden rounded-lg border border-rule bg-sheet">
      {view.kind === "scalar" ? (
        <div className="px-5 py-5">
          <Total {...view} />
        </div>
      ) : null}
      {view.kind === "metrics" ? (
        <div className="px-5 py-5">
          {view.context ? <p className="mb-3 font-medium">{view.context}</p> : null}
          <div className="flex flex-wrap gap-x-10 gap-y-5">
            {view.items.map((item) => (
              <Total key={item.label} {...item} />
            ))}
          </div>
        </div>
      ) : null}

      <div className={cn("flex flex-wrap items-center gap-x-1 border-rule px-2 py-1.5", figures && "border-t", tab && "border-b")}>
        <div className="flex flex-wrap" role="group" aria-label="Show">
          {tabs.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={tab === item}
              // Figures have nothing else to show, so their tabs can close again.
              onClick={() => setTab(tab === item && view.kind !== "table" ? null : item)}
              className={cn("h-8 rounded-md px-3 text-[15px] transition-colors", tab === item ? "bg-band font-medium" : "text-soft hover:text-ink")}
            >
              {TAB_LABELS[item]}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center">
          <span
            title={info.detail}
            hidden={!judged}
            className={cn("items-center gap-1.5 px-2 text-[15px]", judged && "flex", info.state === "verified" ? "text-brand" : info.state === "failed" ? "text-alert" : "text-soft")}
          >
            {info.state === "verified" ? <Tick className="size-4" /> : <CircleAlert className="size-4" />}
            {info.state === "verified" ? "Checked" : info.state === "failed" ? "Failed a check" : "Not checked"}
          </span>
          {rows.length && columns.length ? (
            <>
              <button
                type="button"
                className="icon-btn"
                title={tr("dl_csv")}
                aria-label={tr("dl_csv")}
                onClick={() => downloadText("result.csv", toCsv(columns, rows), "text/csv")}
              >
                <Download className="size-4" />
              </button>
              <button
                type="button"
                className="icon-btn"
                title="Download Excel workbook (Data + Query)"
                aria-label="Download Excel workbook"
                onClick={() =>
                  downloadBytes(
                    "result.xlsx",
                    toXlsxBytes(columns.map((key) => ({ key })), rows, { sql: sql ?? undefined }),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                  )
                }
              >
                <FileSpreadsheet className="size-4" />
              </button>
            </>
          ) : null}
        </div>
      </div>

      {tab === "chart" && spec ? <Chart spec={spec} /> : null}
      {tab === "rows" && view.kind === "table" ? <DataTable columns={view.columns} rows={view.rows} total={Number(result?.total_violations) || undefined} /> : null}
      {tab === "query" && sql ? <CodeBlock code={sql} language="sql" className="m-3" /> : null}
      {tab === "checks" ? (
        <ul className="banded">
          {checks.map((check, index) => (
            <li key={index} className="flex gap-3 px-4 py-2.5">
              {check.passed ? <Tick className="mt-0.5 size-4 shrink-0 text-brand" /> : <X className="mt-1 size-4 shrink-0 text-alert" aria-label="Failed" />}
              <div className="min-w-0">
                <p>{check.name}</p>
                {check.details ? <p className="break-words text-[15px] text-soft">{check.details}</p> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {tab === "source" ? <Evidence provenance={provenance} /> : null}
    </section>
  );
}

export function Answer({
  message,
  onAskAgain,
  onReaskVerbatim,
  askedText,
  busy,
}: {
  message: ChatMessage;
  askedText?: string;
  onAskAgain?: () => void;
  onReaskVerbatim?: () => void;
  busy: boolean;
}) {
  const tr = useT();
  const { toast } = useWorkspace();
  const { metadata } = message;
  const result = metadata?.result as AnswerResult | undefined;
  const parsed = useMemo(() => parseAnswer(message.content), [message.content]);
  const view = useMemo(() => buildResultView(result), [result]);
  const steps = metadata?.activity ?? [];
  const sql = (result?.compiled_sql as string | undefined) ?? steps.findLast((step) => step.data?.sql)?.data?.sql;
  const failed = metadata?.error_code === "ANALYSIS_FAILED";
  const verification = metadata?.verification as AnswerVerification | undefined;
  const provisional = Boolean(result?.rows?.length) && describeVerification(verification, result, parsed).state === "failed";
  const pinId = message.analysis_id || message.id;
  const [pinned, setPinned] = useState(() => readPins().some((item) => item.id === pinId));

  const prose = parsed.narrative || (parsed.isRawSummary ? describeResult(view, parsed.rowsAnalyzed) : "");
  const spec = useMemo(() => (view.kind === "table" ? chartSpec(view.columns, view.rows) : null), [view]);
  const trimmed = view.kind === "table" ? withoutTables(prose) : prose;
  const rawNarrative = FILLER.test(trimmed) ? (spec ? describeChart(spec) : "") : trimmed;
  // When checks fail, drop bold emphasis so unconfirmed figures never look verified.
  const narrative = provisional ? rawNarrative.replace(/\*\*(.*?)\*\*/g, "$1") : rawNarrative;

  return (
    <div className="space-y-4">
      <FinishedSheet steps={steps} onReaskVerbatim={onReaskVerbatim} busy={busy} />
      {provisional ? (
        <p className="flex items-start gap-2 rounded-md border border-alert/40 bg-alert/[0.07] px-4 py-2.5 text-alert">
          <CircleAlert className="mt-0.5 size-5 shrink-0" />
          These numbers failed a check. Open Checks below before you rely on them.
        </p>
      ) : null}
      {failed ? (
        <p role="alert" className="flex items-start gap-2 rounded-md border border-alert/40 bg-alert/[0.07] px-4 py-2.5">
          <CircleAlert className="mt-0.5 size-5 shrink-0 text-alert" />
          <span className="min-w-0 break-words">{parsed.narrative || "This question could not be answered."}</span>
        </p>
      ) : narrative ? (
        <Markdown content={narrative} />
      ) : null}
      {failed ? null : <ResultPanel view={view} spec={spec} message={message} sql={sql} />}
      {result && !failed && message.analysis_id ? <SourceRows analysisId={message.analysis_id} /> : null}
      <div className="-ml-2 flex flex-wrap items-center">
        {failed ? null : <CopyButton text={toAnswerMarkdown(parsed.narrative || message.content, sql ?? undefined)} label={tr("copy_answer")} />}
        {failed ? null : (
          <button
            type="button"
            className="icon-btn"
            title={tr("print_save")}
            aria-label={tr("print_save")}
            onClick={() => window.print()}
          >
            <Printer className="size-4" />
          </button>
        )}
        {failed ? null : (
          <button
            type="button"
            className={cn("icon-btn", pinned && "text-brand")}
            title={pinned ? tr("unpin") : tr("pin")}
            aria-label={pinned ? tr("unpin") : tr("pin")}
            aria-pressed={pinned}
            onClick={() => {
              if (pinned) {
                removePin(pinId);
                setPinned(false);
                toast("Removed from dashboard");
              } else {
                savePin({
                  id: pinId,
                  question: (askedText || parsed.narrative?.replace(/\*+/g, "") || "Pinned analysis").slice(0, 140),
                  sql: sql ?? undefined,
                  fileIds: message.attachments ?? message.file_ids ?? [],
                });
                setPinned(true);
                toast("Pinned to dashboard");
              }
            }}
          >
            <Pin className="size-4" />
          </button>
        )}
        {message.analysis_id && !failed ? <Feedback analysisId={message.analysis_id} /> : null}
        {onAskAgain ? (
          <button type="button" className="icon-btn" title={tr("ask_again")} aria-label={tr("ask_again")} disabled={busy} onClick={onAskAgain}>
            <RotateCcw className="size-4" />
          </button>
        ) : null}
      </div>
    </div>
  );
}
