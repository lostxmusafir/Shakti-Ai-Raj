"use client";

import { useSyncExternalStore } from "react";
import { getSavedLang, t, type Lang } from "@/lib/i18n";

function subscribe(change: () => void) {
  window.addEventListener("zydrakon-lang-change", change);
  window.addEventListener("storage", change);
  return () => {
    window.removeEventListener("zydrakon-lang-change", change);
    window.removeEventListener("storage", change);
  };
}

/** Menu and button words in the language chosen under Settings; re-renders when it changes. */
export function useT(): (key: string) => string {
  const lang = useSyncExternalStore<Lang>(subscribe, getSavedLang, () => "en");
  return (key) => t(lang, key);
}
