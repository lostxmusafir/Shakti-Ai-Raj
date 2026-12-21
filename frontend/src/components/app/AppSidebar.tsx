"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BookOpenCheck, LayoutDashboard, MessageCircle, Monitor, Moon, Pencil, Plus, Search, Sun, Table2, Trash2 } from "lucide-react";
import type { ChatSession } from "@/lib/api";
import { cn } from "@/lib/cn";
import { setTheme, useTheme, type ThemeChoice } from "@/lib/theme";
import { useBrand } from "@/lib/useBrand";
import { useT } from "@/lib/useLang";
import { ConfirmDialog, Mark } from "@/components/ui";
import { messageOf, useWorkspace } from "@/components/app/workspace";

const NAV = [
  { href: "/dashboard", key: "dashboard", icon: LayoutDashboard },
  { href: "/files", key: "data", icon: Table2 },
  { href: "/policies", key: "policies", icon: BookOpenCheck },
];

const THEMES: { id: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "system", label: "Match device", icon: Monitor },
];

export function ThemeSwitch() {
  const theme = useTheme();
  return (
    <div role="radiogroup" aria-label="Theme" className="inline-flex rounded-md border border-rule bg-paper p-0.5">
      {THEMES.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={theme === id}
          aria-label={label}
          title={label}
          onClick={() => setTheme(id)}
          className={cn(
            "grid size-8 place-items-center rounded-[5px] text-soft transition-colors hover:text-ink",
            theme === id && "bg-band text-ink",
          )}
        >
          <Icon className="size-4" />
        </button>
      ))}
    </div>
  );
}

function groupChats(chats: ChatSession[]): [string, ChatSession[]][] {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const day = 86_400_000;
  const groups = new Map<string, ChatSession[]>();
  const sorted = [...chats].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
  for (const chat of sorted) {
    const age = today.getTime() - Date.parse(chat.updated_at);
    const label = age <= 0 ? "Today" : age <= day ? "Yesterday" : age <= 7 * day ? "Last 7 days" : "Earlier";
    groups.set(label, [...(groups.get(label) ?? []), chat]);
  }
  return [...groups];
}

function ChatRow({ chat, active, onNavigate }: { chat: ChatSession; active: boolean; onNavigate: () => void }) {
  const router = useRouter();
  const { renameChat, deleteChat, toast } = useWorkspace();
  const [draft, setDraft] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const tr = useT();

  async function save() {
    const title = draft?.trim();
    setDraft(null);
    if (!title || title === chat.title) return;
    try {
      await renameChat(chat.id, title);
    } catch (err) {
      toast(messageOf(err, "The chat was not renamed."), "bad");
    }
  }

  if (draft !== null) {
    return (
      <input
        autoFocus
        value={draft}
        maxLength={120}
        aria-label="Chat name"
        onChange={(event) => setDraft(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => {
          if (event.key === "Enter") event.currentTarget.blur();
          if (event.key === "Escape") setDraft(null);
        }}
        className="field h-9 px-2"
      />
    );
  }

  return (
    <div className={cn("group relative flex items-center rounded-md hover:bg-band", active && "bg-band")}>
      <Link
        href={`/chat/${chat.id}`}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        title={chat.title}
        className={cn("flex min-w-0 flex-1 items-center gap-2.5 py-1.5 pl-2.5 pr-2 group-focus-within:pr-16 group-hover:pr-16 [@media(hover:none)]:pr-16", active ? "font-medium" : "text-soft")}
      >
        <MessageCircle className="size-4 shrink-0" aria-hidden="true" />
        <span className="truncate">{chat.title}</span>
      </Link>
      <div className="absolute right-1 flex opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100">
        <button type="button" className="grid size-7 place-items-center rounded text-soft hover:text-ink" aria-label={`Rename ${chat.title}`} onClick={() => setDraft(chat.title)}>
          <Pencil className="size-3.5" />
        </button>
        <button type="button" className="grid size-7 place-items-center rounded text-soft hover:text-alert" aria-label={`Delete ${chat.title}`} onClick={() => setConfirming(true)}>
          <Trash2 className="size-3.5" />
        </button>
      </div>
      <ConfirmDialog
        open={confirming}
        title={tr("delete_chat_q")}
        body={`“${chat.title}” and its answers will be removed. Your data files stay.`}
        action={tr("delete_chat")}
        onClose={() => setConfirming(false)}
        onConfirm={async () => {
          try {
            await deleteChat(chat.id);
            setConfirming(false);
            toast("Chat deleted");
            if (active) router.push("/chat");
          } catch (err) {
            toast(messageOf(err, "The chat was not deleted."), "bad");
          }
        }}
      />
    </div>
  );
}

export function AppSidebar({ onSearch, onNavigate }: { onSearch: () => void; onNavigate: () => void }) {
  const pathname = usePathname();
  const { user, chats } = useWorkspace();
  const brand = useBrand();
  const tr = useT();

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-col gap-1 p-3">
        <Link href="/chat" onClick={onNavigate} className="mb-3 flex items-center gap-2.5 rounded-md px-1 py-1">
          <Mark className="size-7" />
          <span className="display text-lg">{brand.name}</span>
        </Link>
        <Link href="/chat" onClick={onNavigate} className="btn btn-quiet justify-start px-2.5">
          <Plus className="size-4" /> {tr("new_question")}
        </Link>
        <button type="button" onClick={onSearch} className="mt-1 flex h-9 items-center gap-2.5 rounded-md px-2.5 text-soft hover:bg-band hover:text-ink">
          <Search className="size-4" /> {tr("search")}
          <kbd className="ml-auto rounded border border-rule px-1.5 font-sans text-xs text-faint">Ctrl K</kbd>
        </button>
        {NAV.map(({ href, key, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={pathname.startsWith(href) ? "page" : undefined}
            className={cn(
              "flex h-9 items-center gap-2.5 rounded-md px-2.5 hover:bg-band hover:text-ink",
              pathname.startsWith(href) ? "bg-band font-medium" : "text-soft",
            )}
          >
            <Icon className="size-4" /> {tr(key)}
          </Link>
        ))}
      </div>

      <nav aria-label="Chats" className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {chats.length === 0 ? <p className="px-2.5 text-faint">{tr("kept_here")}</p> : null}
        {groupChats(chats).map(([label, items]) => (
          <section key={label} className="mb-4">
            <h2 className="px-2.5 pb-1 text-sm text-faint">{tr(label)}</h2>
            {items.map((chat) => (
              <ChatRow key={chat.id} chat={chat} active={pathname === `/chat/${chat.id}`} onNavigate={onNavigate} />
            ))}
          </section>
        ))}
      </nav>

      <div className="flex items-center gap-2 p-3">
        <Link
          href="/account"
          onClick={onNavigate}
          aria-current={pathname === "/account" ? "page" : undefined}
          className={cn("min-w-0 flex-1 rounded-md px-2.5 py-1 hover:bg-band", pathname === "/account" && "bg-band")}
        >
          <span className="block truncate font-medium">{user?.name ?? "Account"}</span>
          <span className="block text-sm leading-tight text-faint">{tr("settings")}</span>
        </Link>
        <ThemeSwitch />
      </div>
    </div>
  );
}
