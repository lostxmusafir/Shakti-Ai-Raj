"use client";

import { useEffect, useState } from "react";
import { ChevronDown, Minus, TriangleAlert, X } from "lucide-react";
import type { ActivityStep } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatElapsed } from "@/lib/format";
import { CodeBlock } from "@/components/chat/CodeBlock";
import { Leaf } from "@/components/LeafLoader";
import { Tick } from "@/components/ui";
import { useT } from "@/lib/useLang";

/** Counts up from `since` while mounted. */
function Clock({ since }: { since: number }) {
  const [now, setNow] = useState(since);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, []);
  return <>{formatElapsed(Math.max(0, now - since))}</>;
}

/** The fixed order of a data question, once its plan has started. */
const PIPELINE: [string, string][] = [
  ["plan", "Planning the query"],
  ["validate", "Checking the plan against your columns"],
  ["execute", "Running the query"],
  ["verify", "Verifying the numbers"],
  ["answer", "Writing the answer"],
];

function upcoming(steps: ActivityStep[]): [string, string][] {
  if (!steps.some((step) => step.key === "plan")) return [];
  const reached = PIPELINE.findLastIndex(([key]) => steps.some((step) => step.key === key));
  return PIPELINE.slice(reached + 1);
}

const ROW = "flex items-start gap-2.5 py-1";
const MARKER = "grid h-6 w-5 shrink-0 place-items-center";

function StepRow({ step, live }: { step: ActivityStep; live: boolean }) {
  const tr = useT();
  const [showSql, setShowSql] = useState(false);
  const running = live && step.state === "running";
  const sql = step.data?.sql;

  return (
    <li className={cn(live && "row-in")}>
      <div className={ROW}>
        <span className={MARKER}>
          {running ? (
            <span className="size-3.5 animate-spin rounded-full border-2 border-dotted border-brand [animation-duration:2.4s]" />
          ) : step.state === "failed" ? (
            <X className="size-4 text-alert" aria-label="Failed" />
          ) : step.state === "warning" ? (
            <TriangleAlert className="size-4 text-live-ink" aria-label="Needs attention" />
          ) : step.state === "done" ? (
            <Tick animate={live} className="size-4 text-brand" />
          ) : (
            <Minus className="size-4 text-faint" aria-label="Not finished" />
          )}
        </span>
        <p className="min-w-0 flex-1 break-words">
          <span className="font-medium">{step.title}</span>
          {step.detail ? <span className="ml-2 text-soft">{step.detail}</span> : null}
          {sql ? (
            <button type="button" aria-expanded={showSql} onClick={() => setShowSql(!showSql)} className="ml-2 text-brand underline-offset-4 hover:underline">
              {tr(showSql ? "hide_query" : "show_query")}
            </button>
          ) : null}
        </p>
        <span className="figure shrink-0 text-[15px] text-faint">
          {!running && step.duration_ms !== undefined && step.duration_ms >= 50 ? formatElapsed(step.duration_ms) : null}
        </span>
      </div>
      {showSql && sql ? <CodeBlock code={sql} language="sql" className="mb-2 ml-7 mt-1" /> : null}
    </li>
  );
}

/** Everything the analyst has done, is doing and will do next. */
export function LiveSheet({ steps }: { steps: ActivityStep[] }) {
  if (!steps.length) return null;
  return (
    <ol aria-label="What the analyst is doing">
      {steps.map((step) => (
        <StepRow key={step.key} step={step} live />
      ))}
      {upcoming(steps).map(([key, title]) => (
        <li key={key} className={cn(ROW, "text-faint")}>
          <span className={MARKER}>
            <span className="size-3.5 rounded-full border-2 border-dotted border-rule" />
          </span>
          {title}
        </li>
      ))}
    </ol>
  );
}

/** The leaf, what it is busy with, and for how long. Stays under whatever has arrived so far. */
export function WorkingLine({
  steps,
  startedAt,
  paused = false,
  stopping = false,
}: {
  steps: ActivityStep[];
  startedAt: number;
  paused?: boolean;
  stopping?: boolean;
}) {
  const tr = useT();
  const current = steps.findLast((step) => step.state === "running")?.title ?? tr(steps.length ? "working" : "sending");
  const label = stopping ? tr("stopping") : paused ? tr("waiting") : current;
  return (
    <div className="flex items-center gap-3 py-1">
      <Leaf still={paused || stopping} className="size-10" />
      <p role="status" className={cn("font-medium", paused || stopping ? "text-soft" : "shimmer")}>
        {label}
      </p>
      {paused ? null : (
        <span className="figure text-[15px] text-faint">
          <Clock since={startedAt} />
        </span>
      )}
    </div>
  );
}

/** One line once the work is finished; opens to every step. */
export function FinishedSheet({
  steps,
  stopped = false,
  onReaskVerbatim,
  busy = false,
}: {
  steps: ActivityStep[];
  stopped?: boolean;
  onReaskVerbatim?: () => void;
  busy?: boolean;
}) {
  const tr = useT();
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  const total = steps.reduce((sum, step) => sum + (step.duration_ms ?? 0), 0);
  const flagged = steps.filter((step) => step.state === "warning" || step.state === "failed").length;
  const restated = steps.find((step) => step.key === "understand" && step.detail?.startsWith("Understood as:"))?.detail;
  return (
    <section>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-2.5 text-left text-soft hover:text-ink">
        <span className={MARKER}>
          {stopped ? <Minus className="size-4 text-faint" /> : flagged ? <TriangleAlert className="size-4 text-live-ink" /> : <Tick className="size-4 text-brand" />}
        </span>
        <span>
          {tr(stopped ? "stopped" : "worked")} {steps.length} {steps.length === 1 ? "step" : tr("steps")}
          {total >= 100 ? ` · ${formatElapsed(total)}` : ""}
          {flagged ? `, ${flagged} ${tr("flagged")}` : ""}
        </span>
        <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
      </button>
      {restated ? (
        <p className="mt-1 pl-7 text-[14px] text-soft">
          {restated}
          {onReaskVerbatim ? (
            <button
              type="button"
              disabled={busy}
              onClick={onReaskVerbatim}
              className="ml-2 text-brand underline-offset-4 hover:underline disabled:opacity-50"
            >
              {tr("not_meant")}
            </button>
          ) : null}
        </p>
      ) : null}
      {open ? (
        <ol className="mt-1">
          {steps.map((step) => (
            <StepRow key={step.key} step={step} live={false} />
          ))}
        </ol>
      ) : null}
    </section>
  );
}
