"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, PinOff } from "lucide-react";
import { PageFrame } from "@/components/app/PageFrame";
import { CodeBlock } from "@/components/chat/CodeBlock";
import { readPins, removePin, type PinnedItem } from "@/lib/pins";

export default function DashboardPage() {
  const [pins, setPins] = useState<PinnedItem[]>(() => readPins());

  return (
    <div className="h-full overflow-y-auto">
      <PageFrame
        title="Dashboard"
        intro="Pinned answers save only the question and query, never raw rows. Re-run any item against its data in chat."
      >
        {pins.length === 0 ? (
          <div className="rounded-lg border border-rule bg-sheet px-6 py-10">
            <p className="text-lg font-medium">No pinned answers yet</p>
            <p className="mt-1 text-soft">Use the pin icon under any answer to keep it here for quick re-runs.</p>
            <Link href="/chat" className="btn btn-primary mt-4 inline-flex">
              Go to chat
            </Link>
          </div>
        ) : (
          <ul className="space-y-4">
            {pins.map((item) => {
              const fileParam = item.fileIds[0] ? `&file=${encodeURIComponent(item.fileIds[0])}` : "";
              const href = `/chat?q=${encodeURIComponent(item.question)}${fileParam}`;
              return (
                <li key={item.id} className="rounded-lg border border-rule bg-sheet p-5">
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-[17px] font-medium">{item.question}</p>
                      <p className="mt-0.5 text-sm text-faint">Pinned {new Date(item.pinnedAt).toLocaleDateString()}</p>
                    </div>
                    <Link href={href} className="btn btn-quiet shrink-0 px-3">
                      <ArrowUpRight className="size-4" /> Re-run
                    </Link>
                    <button
                      type="button"
                      className="icon-btn hover:text-alert"
                      aria-label="Remove pin"
                      title="Remove pin"
                      onClick={() => setPins(removePin(item.id))}
                    >
                      <PinOff className="size-4" />
                    </button>
                  </div>
                  {item.sql ? <CodeBlock code={item.sql} language="sql" className="mt-3" /> : null}
                </li>
              );
            })}
          </ul>
        )}
      </PageFrame>
    </div>
  );
}
