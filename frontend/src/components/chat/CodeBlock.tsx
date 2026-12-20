"use client";

import { cn } from "@/lib/cn";
import { CopyButton } from "@/components/ui";

const SQL_TOKEN =
  /(--[^\n]*)|('(?:[^']|'')*')|("(?:[^"]|"")*")|\b(\d+(?:\.\d+)?)\b|\b(SELECT|FROM|WHERE|GROUP|ORDER|BY|LIMIT|OFFSET|HAVING|WITH|AS|AND|OR|NOT|IN|IS|NULL|LIKE|ILIKE|BETWEEN|CASE|WHEN|THEN|ELSE|END|JOIN|LEFT|RIGHT|INNER|OUTER|FULL|CROSS|ON|USING|UNION|ALL|DISTINCT|ASC|DESC|NULLS|FIRST|LAST|OVER|PARTITION|CAST|TRY_CAST|EXISTS|QUALIFY)\b/gi;

function highlightSql(code: string) {
  const out: React.ReactNode[] = [];
  let last = 0;
  for (const match of code.matchAll(SQL_TOKEN)) {
    if (match.index > last) out.push(code.slice(last, match.index));
    last = match.index + match[0].length;
    const tone = match[1] ? "text-faint" : match[2] || match[4] ? "text-live-ink" : match[5] ? "font-medium text-brand" : "";
    out.push(
      <span key={match.index} className={tone}>
        {match[0]}
      </span>,
    );
  }
  out.push(code.slice(last));
  return out;
}

export function CodeBlock({ code, language, className }: { code: string; language?: string; className?: string }) {
  return (
    <div className={cn("relative rounded-md border border-rule bg-paper", className)}>
      <CopyButton text={code} label="Copy code" className="absolute right-1 top-1 bg-paper" />
      <pre className="overflow-x-auto p-4 pr-12 font-mono text-[13px] leading-relaxed" tabIndex={0}>
        <code>{language?.toLowerCase() === "sql" ? highlightSql(code) : code}</code>
      </pre>
    </div>
  );
}
