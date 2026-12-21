"use client";

import { setPinOwner } from "@/lib/pins";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { CircleAlert, CircleCheck, X } from "lucide-react";
import { api, ApiError, type ChatSession, type StoredFile, type User } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatBytes } from "@/lib/format";
import { getSavedLang, t } from "@/lib/i18n";

export type Tier = "low" | "pro";

export interface Upload {
  id: string;
  name: string;
  progress: number;
  error?: string;
}

interface Toast {
  id: number;
  text: string;
  tone: "good" | "bad";
}

interface Workspace {
  user: User | null;
  chats: ChatSession[];
  files: StoredFile[];
  loading: boolean;
  error: string | null;
  uploads: Upload[];
  reload: () => Promise<void>;
  refreshChats: () => Promise<void>;
  renameChat: (id: string, title: string) => Promise<void>;
  deleteChat: (id: string) => Promise<void>;
  uploadFiles: (files: File[]) => Promise<StoredFile[]>;
  dismissUpload: (id: string) => void;
  deleteFile: (id: string) => Promise<void>;
  /** Create a chat, send its first question and open it. */
  startChat: (question: string, fileIds: string[], tier: Tier) => Promise<void>;
  toast: (text: string, tone?: Toast["tone"]) => void;
  signOut: () => Promise<void>;
}

const MAX_BYTES = 50 * 1024 * 1024;
export const ACCEPTED_FILES = ".csv,.xlsx,.xls,.parquet";

const Context = createContext<Workspace | null>(null);

export function useWorkspace(): Workspace {
  const value = useContext(Context);
  if (!value) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return value;
}

export function messageOf(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

function checkFile(file: File): string | null {
  const extension = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
  if (!ACCEPTED_FILES.split(",").includes(extension)) return "Use a CSV, Excel or Parquet file.";
  if (file.size > MAX_BYTES) return `This file is ${formatBytes(file.size)}. The limit is 50 MB.`;
  if (file.size === 0) return "This file is empty.";
  return null;
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [chats, setChats] = useState<ChatSession[]>([]);
  const [files, setFiles] = useState<StoredFile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const counter = useRef(0);

  const toast = useCallback((text: string, tone: Toast["tone"] = "good") => {
    counter.current += 1;
    const id = counter.current;
    setToasts((list) => [...list.slice(-2), { id, text, tone }]);
    setTimeout(() => setToasts((list) => list.filter((item) => item.id !== id)), tone === "bad" ? 7000 : 3500);
  }, []);

  const load = useCallback(async () => {
    try {
      const [me, chatList, fileList] = await Promise.all([api.getMe(), api.listChats(), api.listFiles()]);
      setPinOwner(me.id);
      setUser(me);
      setChats(chatList);
      setFiles(fileList);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return; // already heading to sign-in
      setError(messageOf(err, "Your workspace could not be loaded."));
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    // State is only set after the requests settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const refreshChats = useCallback(async () => {
    try {
      setChats(await api.listChats());
    } catch {
      /* the list refreshes again after the next answer */
    }
  }, []);

  const uploadFiles = useCallback(
    async (incoming: File[]) => {
      const stored = await Promise.all(
        incoming.map(async (file) => {
          counter.current += 1;
          const id = `upload-${counter.current}`;
          const patch = (change: Partial<Upload>) =>
            setUploads((list) => list.map((item) => (item.id === id ? { ...item, ...change } : item)));
          const problem = checkFile(file);
          setUploads((list) => [...list, { id, name: file.name, progress: 0, error: problem ?? undefined }]);
          if (problem) return null;
          try {
            const saved = await api.uploadFile(file, (progress) => patch({ progress }));
            setFiles((list) => [saved, ...list.filter((item) => item.id !== saved.id)]);
            setUploads((list) => list.filter((item) => item.id !== id));
            return saved;
          } catch (err) {
            patch({ error: messageOf(err, "The upload failed. Try again.") });
            return null;
          }
        }),
      );
      const done = stored.filter((file): file is StoredFile => file !== null);
      if (done.length) toast(`${t(getSavedLang(), "added")} ${done.length === 1 ? done[0].original_name : `${done.length} ${t(getSavedLang(), "files_word")}`}`);
      return done;
    },
    [toast],
  );

  const value = useMemo<Workspace>(
    () => ({
      user,
      chats,
      files,
      loading,
      error,
      uploads,
      toast,
      refreshChats,
      uploadFiles,
      reload: async () => {
        setLoading(true);
        await load();
      },
      dismissUpload: (id) => setUploads((list) => list.filter((item) => item.id !== id)),
      renameChat: async (id, title) => {
        const saved = await api.renameChat(id, title);
        setChats((list) => list.map((chat) => (chat.id === id ? { ...chat, title: saved.title } : chat)));
      },
      deleteChat: async (id) => {
        await api.deleteChat(id);
        setChats((list) => list.filter((chat) => chat.id !== id));
      },
      deleteFile: async (id) => {
        await api.deleteFile(id);
        setFiles((list) => list.filter((file) => file.id !== id));
      },
      startChat: async (question, fileIds, tier) => {
        const chat = await api.createChat();
        try {
          await api.sendMessage(chat.id, question, fileIds, tier);
        } catch (err) {
          // Don't leave an empty chat behind when the question never went out.
          await api.deleteChat(chat.id).catch(() => undefined);
          throw err;
        }
        router.push(`/chat/${chat.id}`);
        void refreshChats();
      },
      signOut: async () => {
        await api.logout();
        router.replace("/login");
      },
    }),
    [user, chats, files, loading, error, uploads, toast, refreshChats, uploadFiles, load, router],
  );

  return (
    <Context.Provider value={value}>
      {children}
      <div role="status" className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-[min(22rem,calc(100vw-2.5rem))] flex-col gap-2">
        {toasts.map((item) => (
          <div
            key={item.id}
            className={cn(
              "row-in pointer-events-auto flex items-start gap-2.5 rounded-md border bg-sheet px-3.5 py-2.5 shadow-lg shadow-ink/10",
              item.tone === "bad" ? "border-alert/50" : "border-rule",
            )}
          >
            {item.tone === "bad" ? (
              <CircleAlert className="mt-0.5 size-5 shrink-0 text-alert" />
            ) : (
              <CircleCheck className="mt-0.5 size-5 shrink-0 text-brand" />
            )}
            <p className="min-w-0 flex-1 break-words">{item.text}</p>
            <button
              type="button"
              aria-label="Dismiss"
              className="mt-0.5 text-faint hover:text-ink"
              onClick={() => setToasts((list) => list.filter((other) => other.id !== item.id))}
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </Context.Provider>
  );
}
