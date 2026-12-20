/** Pinned answers store only the question/plan reference, never raw rows. */
export interface PinnedItem {
  id: string;
  question: string;
  sql?: string;
  plan?: Record<string, unknown>;
  fileIds: string[];
  pinnedAt: string;
}

const STORAGE_KEY = "zydrakon-pins";

export function readPins(): PinnedItem[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(raw) ? raw.filter((item): item is PinnedItem => typeof item?.id === "string" && typeof item?.question === "string") : [];
  } catch {
    return [];
  }
}

export function savePin(item: Omit<PinnedItem, "pinnedAt">): PinnedItem[] {
  const next = [{ ...item, pinnedAt: new Date().toISOString() }, ...readPins().filter((existing) => existing.id !== item.id)].slice(0, 50);
  if (typeof window !== "undefined") {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  }
  return next;
}

export function removePin(id: string): PinnedItem[] {
  const next = readPins().filter((item) => item.id !== id);
  if (typeof window !== "undefined") {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  }
  return next;
}
