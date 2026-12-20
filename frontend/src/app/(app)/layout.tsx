"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Menu, Search, X } from "lucide-react";
import Link from "next/link";
import { AppSidebar } from "@/components/app/AppSidebar";
import { CommandPalette } from "@/components/app/CommandPalette";
import { useWorkspace, WorkspaceProvider } from "@/components/app/workspace";
import { ErrorNote, Mark } from "@/components/ui";
import { LeafLoader } from "@/components/LeafLoader";
import { useBrand } from "@/lib/useBrand";

function Shell({ children }: { children: ReactNode }) {
  const { loading, error, user, reload } = useWorkspace();
  const brand = useBrand();
  const [searching, setSearching] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching((open) => !open);
      } else if (event.key === "Escape") {
        setMenuOpen(false);
      } else if (event.key === "/" && !(event.target as HTMLElement).closest("input, textarea, select, dialog")) {
        const composer = document.getElementById("composer");
        if (composer) {
          event.preventDefault();
          composer.focus();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (!user) {
    return (
      <main className="grid min-h-dvh place-items-center p-6">
        {error && !loading ? (
          <div className="w-full max-w-lg space-y-4">
            <h1 className="display text-3xl">Your workspace didn’t load</h1>
            <ErrorNote onRetry={() => void reload()}>{error}</ErrorNote>
          </div>
        ) : (
          <LeafLoader label="Opening your workspace" />
        )}
      </main>
    );
  }

  return (
    <div className="flex h-dvh overflow-hidden">
      <a href="#main" className="btn btn-primary fixed left-3 top-3 z-50 -translate-y-20 focus:translate-y-0">
        Skip to content
      </a>
      <aside className="hidden w-[17rem] shrink-0 lg:block">
        <AppSidebar onSearch={() => setSearching(true)} onNavigate={() => undefined} />
      </aside>

      {menuOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-ink/40" onClick={() => setMenuOpen(false)} />
          <aside className="relative h-full w-[min(19rem,85vw)] border-r border-rule bg-paper">
            <button type="button" aria-label="Close menu" className="icon-btn absolute right-2 top-3.5 z-10" onClick={() => setMenuOpen(false)}>
              <X className="size-5" />
            </button>
            <AppSidebar
              onSearch={() => {
                setMenuOpen(false);
                setSearching(true);
              }}
              onNavigate={() => setMenuOpen(false)}
            />
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col bg-sheet lg:my-2 lg:mr-2 lg:overflow-hidden lg:rounded-xl lg:border lg:border-rule">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-rule bg-sheet px-2 lg:hidden">
          <button type="button" className="icon-btn" aria-label="Open menu" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}>
            <Menu className="size-5" />
          </button>
          <Link href="/chat" className="flex flex-1 items-center gap-2" aria-label="New question">
            <Mark className="size-6" />
            <span className="display">{brand.name}</span>
          </Link>
          <button type="button" className="icon-btn" aria-label="Search" onClick={() => setSearching(true)}>
            <Search className="size-5" />
          </button>
        </div>
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 outline-none">
          {children}
        </main>
      </div>
      <CommandPalette open={searching} onClose={() => setSearching(false)} />
    </div>
  );
}

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceProvider>
      <Shell>{children}</Shell>
    </WorkspaceProvider>
  );
}
