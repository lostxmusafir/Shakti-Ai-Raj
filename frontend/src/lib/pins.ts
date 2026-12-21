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

/** Pins belong to one account: two people sharing a browser must not see each other's questions. */
let owner = "";
const storageKey = () => `${STORAGE_KEY}:${owner}`;

export function setPinOwner(userId: string): void {
  owner = userId;
  // Pins saved before they were kept per account move to whoever signs in first.
  const shared = localStorage.getItem(STORAGE_KEY);
  if (shared === null || !userId) return;
  if (localStorage.getItem(storageKey()) === null) localStorage.setItem(storageKey(), shared);
  localStorage.removeItem(STORAGE_KEY);
}

export function readPins(): PinnedItem[] {
  if (typeof window === "undefined" || !owner) return [];
  try {
    const raw = JSON.parse(localStorage.getItem(storageKey()) || "[]");
    return Array.isArray(raw) ? raw.filter((item): item is PinnedItem => typeof item?.id === "string" && typeof item?.question === "string") : [];
  } catch {
    return [];
  }
}

export function savePin(item: Omit<PinnedItem, "pinnedAt">): PinnedItem[] {
  const next = [{ ...item, pinnedAt: new Date().toISOString() }, ...readPins().filter((existing) => existing.id !== item.id)].slice(0, 50);
  if (typeof window !== "undefined") {
    localStorage.setItem(storageKey(), JSON.stringify(next));
  }
  return next;
}

export function removePin(id: string): PinnedItem[] {
  const next = readPins().filter((item) => item.id !== id);
  if (typeof window !== "undefined") {
    localStorage.setItem(storageKey(), JSON.stringify(next));
  }
  return next;
}
