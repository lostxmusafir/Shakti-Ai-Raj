"use client";

import { useEffect, useState, type ReactNode } from "react";
import { LogOut } from "lucide-react";
import { api, type HealthStatus } from "@/lib/api";
import { PageFrame } from "@/components/app/PageFrame";
import { ROLES } from "@/lib/format";
import { ThemeSwitch } from "@/components/app/AppSidebar";
import { getSavedLang, saveLang, type Lang } from "@/lib/i18n";
import { People } from "@/components/app/People";
import { messageOf, useWorkspace } from "@/components/app/workspace";
import { useT } from "@/lib/useLang";

const SHORTCUTS: [string, string][] = [
  ["Search everything", "Ctrl K"],
  ["Jump to the question box", "/"],
  ["Send your question", "Enter"],
  ["Start a new line", "Shift Enter"],
  ["Close a panel or menu", "Esc"],
];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-8 gap-y-3 border-t border-rule py-6 md:grid-cols-[13rem_1fr]">
      <h2 className="text-lg font-medium">{title}</h2>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function Lines({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="banded overflow-hidden rounded-lg border border-rule bg-sheet">
      {items.map(([term, value]) => (
        <div key={term} className="flex items-center justify-between gap-6 px-4 py-2.5">
          <dt className="text-soft">{term}</dt>
          <dd className="min-w-0 break-words text-right">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function AccountPage() {
  const tr = useT();
  const { user, files, chats, signOut } = useWorkspace();
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [lang, setLang] = useState<Lang>(() => getSavedLang());

  useEffect(() => {
    let live = true;
    api
      .getHealth()
      .then((status) => live && setHealth(status))
      .catch((err) => live && setProblem(messageOf(err, "The server did not respond.")));
    return () => {
      live = false;
    };
  }, []);

  if (!user) return null;
  const provider = health?.services?.ai_provider ?? "";
  return (
    <div className="h-full overflow-y-auto">
      <PageFrame
        title={tr("account_title")}
        intro={tr("account_intro")}
        action={
          <button type="button" className="btn btn-quiet" onClick={() => void signOut()}>
            <LogOut className="size-4" /> {tr("sign_out")}
          </button>
        }
      >
        <Section title={tr("sec_you")}>
          <Lines
            items={[
              ["Name", user.name],
              ["Email", user.email],
              ["Role", ROLES[user.role] ?? user.role],
              ["Unit", (user.unit_id || "None").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())],
              ["Chats", chats.length],
              ["Files", files.length],
            ]}
          />
        </Section>
        {user.role === "tech_admin" ? (
          <Section title={tr("sec_people")}>
            <People me={user.id} />
          </Section>
        ) : null}
        <Section title={tr("sec_look")}>
          <ThemeSwitch />
        </Section>
        <Section title={tr("language")}>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Interface language">
            {([
              ["en", "English"],
              ["hinglish", "Hinglish"],
              ["hi", "हिन्दी"],
            ] as [Lang, string][]).map(([code, label]) => (
              <button
                key={code}
                type="button"
                onClick={() => {
                  saveLang(code);
                  setLang(code);
                }}
                aria-pressed={lang === code}
                className={code === lang ? "btn btn-primary px-3" : "btn btn-quiet px-3"}
              >
                {label}
              </button>
            ))}
          </div>
        </Section>
        <Section title={tr("sec_system")}>
          {problem ? (
            <p role="alert" className="text-alert">
              {problem}
            </p>
          ) : (
            <Lines
              items={[
                ["Server", health ? (health.status === "healthy" ? "Running" : health.status) : "Checking"],
                ["Database", health ? (health.database.connected ? "Connected" : "Not connected") : "Checking"],
                ["AI model provider", health ? (provider === "mock" ? "Built-in test model" : provider.charAt(0).toUpperCase() + provider.slice(1)) : "Checking"],
                ["Last provider used", health?.services?.last_provider ?? "None yet"],
              ]}
            />
          )}
        </Section>
        <Section title={tr("sec_keys")}>
          <Lines items={SHORTCUTS.map(([action, keys]) => [action, <kbd key={keys} className="rounded border border-rule bg-paper px-2 py-0.5 font-sans text-[15px]">{keys}</kbd>])} />
        </Section>
      </PageFrame>
    </div>
  );
}
