"use client";

import { useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { api, type Policy, type PolicyRule } from "@/lib/api";
import { cn } from "@/lib/cn";
import { PageFrame } from "@/components/app/PageFrame";
import { messageOf, useWorkspace } from "@/components/app/workspace";
import { ErrorNote, Modal } from "@/components/ui";
import { LeafLoader } from "@/components/LeafLoader";

const SEVERITY = ["critical", "high", "medium", "low"];
const OPERATORS: Record<string, string> = {
  equals: "is",
  not_equals: "is not",
  greater_than: "is more than",
  less_than: "is less than",
  not_in: "is not one of",
  contains: "contains",
};

/** Read a rule's condition as a sentence. */
function condition(rule: PolicyRule): string {
  const { field, operator, value, value_source } = rule.condition;
  const target = value_source ?? (Array.isArray(value) ? value.join(", ") : value === true ? "yes" : value === false ? "no" : String(value ?? "empty"));
  return `${field.replace(/_/g, " ")} ${OPERATORS[operator] ?? operator.replace(/_/g, " ")} ${String(target).replace(/_/g, " ")}`;
}

function CheckDialog({ policy, onClose }: { policy: Policy; onClose: () => void }) {
  const { files, startChat, toast } = useWorkspace();
  const usable = files.filter((file) => file.status !== "error");
  const [fileId, setFileId] = useState(usable[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  return (
    <Modal open onClose={onClose} title={`Check a file against ${policy.title}`}>
      {usable.length ? (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            setBusy(true);
            try {
              await startChat(`Check this data against policy ${policy.policy_code} and list every violation`, [fileId], "low");
            } catch (err) {
              toast(messageOf(err, "The check did not start."), "bad");
              setBusy(false);
            }
          }}
        >
          <label className="block">
            <span className="mb-1 block font-medium">File</span>
            <select value={fileId} onChange={(event) => setFileId(event.target.value)} className="field">
              {usable.map((file) => (
                <option key={file.id} value={file.id}>
                  {file.original_name}
                </option>
              ))}
            </select>
          </label>
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" className="btn btn-quiet" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? <LoaderCircle className="size-4 animate-spin" /> : null} Check file
            </button>
          </div>
        </form>
      ) : (
        <p className="text-soft">Upload a file on the Data page first, then come back to check it.</p>
      )}
    </Modal>
  );
}

export default function PoliciesPage() {
  const [policies, setPolicies] = useState<Policy[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState("all");
  const [checking, setChecking] = useState<Policy | null>(null);

  useEffect(() => {
    let live = true;
    api
      .listPolicies()
      .then((list) => live && setPolicies(list))
      .catch((err) => live && setError(messageOf(err, "Policies could not be loaded.")));
    return () => {
      live = false;
    };
  }, [attempt]);

  const needle = query.trim().toLowerCase();
  const shown = (policies ?? [])
    .map((policy) => {
      const named = `${policy.title} ${policy.policy_code} ${policy.department}`.toLowerCase().includes(needle);
      const rules = policy.rules.filter(
        (rule) =>
          (severity === "all" || rule.severity === severity) &&
          (named || `${rule.rule_id} ${rule.description} ${rule.condition.field}`.toLowerCase().includes(needle)),
      );
      return { policy, rules };
    })
    .filter(({ rules }) => rules.length > 0 || (!needle && severity === "all"));

  return (
    <div className="h-full overflow-y-auto">
      <PageFrame title="Policies" intro="The rules your organisation has set. Check any file against them and get back the rows that break one.">
        {error ? (
          <ErrorNote
            onRetry={() => {
              setError(null);
              setAttempt(attempt + 1);
            }}
          >
            {error}
          </ErrorNote>
        ) : !policies ? (
          <LeafLoader label="Opening the rule books" />
        ) : policies.length === 0 ? (
          <p className="text-soft">No policies apply to your unit yet. An administrator adds them.</p>
        ) : (
          <>
            <div className="mb-6 flex flex-wrap gap-3">
              <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find a rule" aria-label="Find a rule" className="field max-w-xs" />
              <select value={severity} onChange={(event) => setSeverity(event.target.value)} aria-label="Severity" className="field w-auto">
                <option value="all">Any severity</option>
                {SEVERITY.map((level) => (
                  <option key={level} value={level}>
                    {level.charAt(0).toUpperCase() + level.slice(1)}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-8">
              {shown.map(({ policy, rules }) => (
                <section key={policy.id} className="overflow-hidden rounded-lg border border-rule bg-sheet">
                  <header className="flex flex-wrap items-start justify-between gap-4 border-b border-rule px-5 py-4">
                    <div className="min-w-0 flex-1 basis-72">
                      <h2 className="display text-2xl">{policy.title}</h2>
                      <p className="mt-1 max-w-[65ch] text-soft">{policy.description}</p>
                      <p className="mt-1 text-[15px] text-faint">
                        {policy.policy_code}, version {policy.version}, {policy.department}
                        {policy.status !== "active" ? `, ${policy.status}` : ""}
                      </p>
                    </div>
                    <button type="button" className="btn btn-primary" onClick={() => setChecking(policy)}>
                      Check a file
                    </button>
                  </header>
                  <ul className="banded">
                    {rules.map((rule) => (
                      <li key={rule.rule_id} className="flex flex-wrap gap-x-5 gap-y-1 px-5 py-3">
                        <div className="min-w-0 flex-1 basis-72">
                          <p>{rule.description}</p>
                          <p className="text-[15px] text-soft">Breaks when {condition(rule)}</p>
                        </div>
                        <p className={cn("text-[15px]", ["critical", "high"].includes(rule.severity) ? "font-medium text-alert" : "text-live-ink")}>
                          {rule.severity.charAt(0).toUpperCase() + rule.severity.slice(1)}
                        </p>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              {shown.length === 0 ? <p className="text-soft">No rule matches that search.</p> : null}
            </div>
          </>
        )}
      </PageFrame>
      {checking ? <CheckDialog policy={checking} onClose={() => setChecking(null)} /> : null}
    </div>
  );
}
