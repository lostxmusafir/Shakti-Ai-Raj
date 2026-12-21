"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpenCheck, FileSpreadsheet, LayoutDashboard, MessageSquareText, Moon, Plus, Search, Sun, Table2, UserRound, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { setTheme } from "@/lib/theme";
import { useWorkspace } from "@/components/app/workspace";

interface Item {
  id: string;
  label: string;
  hint: string;
  icon: LucideIcon;
  run: () => void;
}

function PaletteBody({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const { chats, files } = useWorkspace();
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);

  const go = (href: string) => () => router.push(href);
  const items: Item[] = [
    { id: "new", label: "New question", hint: "Go", icon: Plus, run: go("/chat") },
    { id: "dashboard", label: "Dashboard", hint: "Go", icon: LayoutDashboard, run: go("/dashboard") },
    { id: "data", label: "Data", hint: "Go", icon: Table2, run: go("/files") },
    { id: "policies", label: "Policies", hint: "Go", icon: BookOpenCheck, run: go("/policies") },
    { id: "account", label: "Account and settings", hint: "Go", icon: UserRound, run: go("/account") },
    { id: "light", label: "Use light theme", hint: "Theme", icon: Sun, run: () => setTheme("light") },
    { id: "dark", label: "Use dark theme", hint: "Theme", icon: Moon, run: () => setTheme("dark") },
    ...chats.map((chat) => ({ id: chat.id, label: chat.title, hint: "Chat", icon: MessageSquareText, run: go(`/chat/${chat.id}`) })),
    ...files.map((file) => ({ id: file.id, label: file.original_name, hint: "Ask about file", icon: FileSpreadsheet, run: go(`/chat?file=${file.id}`) })),
  ];
  const words = query.trim().toLowerCase().split(/\s+/);
  const matches = items.filter((item) => words.every((word) => item.label.toLowerCase().includes(word))).slice(0, 40);
  const selected = Math.min(index, matches.length - 1);

  const move = (next: number) => {
    setIndex(next);
    listRef.current?.children[next]?.scrollIntoView({ block: "nearest" });
  };
  const choose = (item?: Item) => {
    if (!item) return;
    onClose();
    item.run();
  };

  return (
    <>
      <div className="flex items-center gap-3 border-b border-rule px-4">
        <Search className="size-5 shrink-0 text-faint" />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          aria-activedescendant={matches[selected] ? `palette-${matches[selected].id}` : undefined}
          aria-label="Search chats, files and pages"
          placeholder="Search chats, files and pages"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              move((selected + 1) % matches.length || 0);
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              move((selected - 1 + matches.length) % matches.length || 0);
            } else if (event.key === "Enter") {
              event.preventDefault();
              choose(matches[selected]);
            }
          }}
          className="h-14 w-full bg-transparent text-lg outline-none placeholder:text-faint"
        />
      </div>
      <div id="palette-list" role="listbox" aria-label="Results" ref={listRef} className="max-h-[min(24rem,60vh)] overflow-y-auto p-2">
        {matches.map((item, position) => (
          <div
            key={item.id}
            id={`palette-${item.id}`}
            role="option"
            aria-selected={position === selected}
            onMouseMove={() => setIndex(position)}
            onClick={() => choose(item)}
            className={cn("flex cursor-pointer items-center gap-3 rounded-md px-3 py-2", position === selected && "bg-band")}
          >
            <item.icon className="size-4 shrink-0 text-soft" />
            <span className="min-w-0 flex-1 truncate">{item.label}</span>
            <span className="text-sm text-faint">{item.hint}</span>
          </div>
        ))}
      </div>
      {matches.length === 0 ? <p className="px-5 pb-6 pt-2 text-soft">Nothing matches “{query.trim()}”.</p> : null}
    </>
  );
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (open && !dialog?.open) dialog?.showModal();
    if (!open && dialog?.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-label="Search"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className="mx-auto mt-[12vh] w-[min(38rem,calc(100vw-2rem))] overflow-hidden rounded-lg border border-rule bg-sheet p-0 text-ink"
    >
      {open ? <PaletteBody onClose={onClose} /> : null}
    </dialog>
  );
}
