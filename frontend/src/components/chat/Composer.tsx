"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { ArrowUp, FileSpreadsheet, LoaderCircle, Plus, Square, Upload as UploadIcon, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatNumber, shortFileName } from "@/lib/format";
import { ACCEPTED_FILES, messageOf, useWorkspace, type Tier } from "@/components/app/workspace";
import { useT } from "@/lib/useLang";

const MAX_LENGTH = 8000;
export const MAX_FILES = 10;
const TIER_KEY = "analyst-tier";
const tierListeners = new Set<() => void>();

function useTier(): [Tier, (tier: Tier) => void] {
  const tier = useSyncExternalStore<Tier>(
    (listener) => {
      tierListeners.add(listener);
      return () => tierListeners.delete(listener);
    },
    () => (localStorage.getItem(TIER_KEY) === "pro" ? "pro" : "low"),
    () => "low",
  );
  return [
    tier,
    (next) => {
      localStorage.setItem(TIER_KEY, next);
      tierListeners.forEach((listener) => listener());
    },
  ];
}

/** Progress and problems of files on their way up. */
export function UploadList({ className }: { className?: string }) {
  const { uploads, dismissUpload } = useWorkspace();
  if (!uploads.length) return null;
  return (
    <ul className={cn("space-y-2", className)}>
      {uploads.map((item) => (
        <li key={item.id} className="rounded-md border border-rule bg-sheet px-3 py-2">
          <div className="flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate">{item.name}</span>
            {item.error ? (
              <button type="button" className="text-faint hover:text-ink" aria-label={`Dismiss ${item.name}`} onClick={() => dismissUpload(item.id)}>
                <X className="size-4" />
              </button>
            ) : (
              <span className="figure text-[15px] text-soft">{item.progress >= 1 ? "Reading columns" : `${Math.round(item.progress * 100)}%`}</span>
            )}
          </div>
          {item.error ? (
            <p role="alert" className="text-[15px] text-alert">
              {item.error}
            </p>
          ) : (
            <div className="mt-1.5 h-1 overflow-hidden rounded-sm bg-band" role="progressbar" aria-label={`Uploading ${item.name}`} aria-valuenow={Math.round(item.progress * 100)} aria-valuemin={0} aria-valuemax={100}>
              <div className={cn("h-full bg-brand transition-[width]", item.progress >= 1 && "scan !w-1/3 bg-live")} style={{ width: `${item.progress * 100}%` }} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

function DataPicker({ selected, onChange, onUpload, onClose }: { selected: string[]; onChange: (ids: string[]) => void; onUpload: () => void; onClose: () => void }) {
  const { files } = useWorkspace();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function onDown(event: Event) {
      if (!ref.current?.parentElement?.contains(event.target as Node)) onClose();
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  return (
    <div ref={ref} role="dialog" aria-label="Choose data" className="absolute bottom-full left-0 z-20 mb-2 w-[min(24rem,calc(100vw-3rem))] rounded-lg border border-rule bg-sheet shadow-xl shadow-ink/10">
      {files.length ? (
        <div className="max-h-72 overflow-y-auto p-1.5">
          {files.map((file) => {
            const checked = selected.includes(file.id);
            return (
              <label key={file.id} className={cn("flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-1.5 hover:bg-band", file.status === "error" && "cursor-not-allowed opacity-60")}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={file.status === "error" || (!checked && selected.length >= MAX_FILES)}
                  onChange={() => onChange(checked ? selected.filter((id) => id !== file.id) : [...selected, file.id])}
                  className="size-4 shrink-0 accent-[rgb(var(--brand))]"
                />
                <span className="min-w-0">
                  <span className="block truncate">{file.original_name}</span>
                  <span className="figure block text-sm leading-tight text-faint">
                    {file.status === "error" ? "Could not be read" : `${formatNumber(file.schema_profile?.row_count ?? 0)} rows`}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      ) : (
        <p className="p-4 text-soft">No data yet. Upload a CSV, Excel or Parquet file.</p>
      )}
      <div className="border-t border-rule p-1.5">
        <button type="button" onClick={onUpload} className="flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left font-medium hover:bg-band">
          <UploadIcon className="size-4" /> Upload a file
        </button>
      </div>
    </div>
  );
}

/** Wraps a page so files can be dropped anywhere on it. */
export function DropZone({ onFiles, children, className }: { onFiles: (files: File[]) => void; children: ReactNode; className?: string }) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const hasFiles = (event: React.DragEvent) => event.dataTransfer.types.includes("Files");
  return (
    <div
      className={cn("relative", className)}
      onDragEnter={(event) => {
        if (!hasFiles(event)) return;
        depth.current += 1;
        setOver(true);
      }}
      onDragLeave={(event) => {
        if (!hasFiles(event)) return;
        depth.current = Math.max(0, depth.current - 1);
        if (depth.current === 0) setOver(false);
      }}
      onDragOver={(event) => {
        if (hasFiles(event)) event.preventDefault();
      }}
      onDrop={(event) => {
        if (!hasFiles(event)) return;
        event.preventDefault();
        depth.current = 0;
        setOver(false);
        onFiles([...event.dataTransfer.files]);
      }}
    >
      {children}
      {over ? (
        <div className="pointer-events-none absolute inset-3 z-30 grid place-items-center rounded-lg border-2 border-dashed border-brand bg-paper/95">
          <p className="display text-2xl">Drop to add this data</p>
        </div>
      ) : null}
    </div>
  );
}

export function Composer({
  value,
  onChange,
  fileIds,
  onFilesChange,
  onSend,
  onStop,
  running = false,
  blocked,
  autoFocus,
  placeholder,
}: {
  value: string;
  onChange: (text: string) => void;
  fileIds: string[];
  onFilesChange: (ids: string[]) => void;
  /** Rejects when the question was not accepted, so the text can be kept. */
  onSend: (text: string, tier: Tier) => Promise<void>;
  onStop?: () => void;
  running?: boolean;
  blocked?: string;
  autoFocus?: boolean;
  placeholder?: string;
}) {
  const { files, uploadFiles, toast } = useWorkspace();
  const [tier, setTier] = useTier();
  const tr = useT();
  const [picking, setPicking] = useState(false);
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);

  // Grow with the text, up to a third of the screen.
  useEffect(() => {
    const element = area.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, window.innerHeight / 3)}px`;
  }, [value]);

  const ready = value.trim().length > 0 && !running && !sending && !blocked;

  async function submit() {
    if (!ready) return;
    const text = value.trim();
    setSending(true);
    onChange("");
    try {
      await onSend(text, tier);
    } catch (err) {
      onChange(text);
      toast(messageOf(err, "Your question was not sent. Try again."), "bad");
    }
    setSending(false);
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="rounded-2xl border border-rule bg-sheet shadow-[0_6px_24px_-8px_rgb(var(--ink)/0.14)] focus-within:border-brand/60"
    >
      {fileIds.length ? (
        <ul className="flex flex-wrap gap-1.5 px-3 pt-3" aria-label="Data this question will use">
          {fileIds.map((id) => {
            const file = files.find((item) => item.id === id);
            if (!file) return null;
            return (
              <li key={id} className="flex items-center gap-1.5 rounded-md bg-band py-0.5 pl-2 pr-1 text-[15px]" title={file.original_name}>
                <FileSpreadsheet className="size-4 text-brand" />
                {shortFileName(file.original_name, 34)}
                <button type="button" className="grid size-6 place-items-center rounded text-soft hover:text-ink" aria-label={`Remove ${file.original_name}`} onClick={() => onFilesChange(fileIds.filter((other) => other !== id))}>
                  <X className="size-3.5" />
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
      <textarea
        id="composer"
        ref={area}
        rows={1}
        value={value}
        autoFocus={autoFocus}
        maxLength={MAX_LENGTH}
        disabled={Boolean(blocked)}
        placeholder={blocked ?? placeholder ?? tr("ask_data")}
        aria-label="Your question"
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          // Enter also confirms a word in Hindi and other input methods; don't send then.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            void submit();
          }
        }}
        className="block w-full resize-none bg-transparent px-4 pb-1 pt-3.5 text-[17px] outline-none placeholder:text-faint disabled:cursor-not-allowed"
      />
      <div className="flex items-center gap-2 p-2">
        <div className="relative">
          <button type="button" className="btn text-soft hover:bg-band hover:text-ink" aria-expanded={picking} aria-haspopup="dialog" onClick={() => setPicking(!picking)}>
            <Plus className="size-4" /> {tr("data")}
          </button>
          {picking ? (
            <DataPicker selected={fileIds} onChange={onFilesChange} onClose={() => setPicking(false)} onUpload={() => input.current?.click()} />
          ) : null}
        </div>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPTED_FILES}
          className="sr-only"
          tabIndex={-1}
          aria-label="Upload data"
          onChange={async (event) => {
            const chosen = [...(event.target.files ?? [])];
            event.target.value = "";
            setPicking(false);
            const saved = await uploadFiles(chosen);
            if (saved.length) onFilesChange([...fileIds, ...saved.map((file) => file.id)].slice(0, MAX_FILES));
          }}
        />
        <div role="radiogroup" aria-label="How hard to think" className="ml-auto flex rounded-md border border-rule p-0.5 text-[15px]">
          {(
            [
              ["low", tr("quick"), "Fast answers for everyday questions"],
              ["pro", tr("thorough"), "A stronger model for harder questions. Takes longer."],
            ] as const
          ).map(([id, label, hint]) => (
            <button key={id} type="button" role="radio" aria-checked={tier === id} title={hint} onClick={() => setTier(id)} className={cn("h-7 rounded px-2.5", tier === id ? "bg-band font-medium" : "text-soft hover:text-ink")}>
              {label}
            </button>
          ))}
        </div>
        {running && onStop ? (
          <button type="button" className="btn btn-quiet" onClick={onStop}>
            <Square className="size-3.5 fill-current" /> {tr("stop")}
          </button>
        ) : (
          <button type="submit" className="btn btn-primary w-9 rounded-full px-0" disabled={!ready} aria-label="Send question" title="Send question">
            {sending ? <LoaderCircle className="size-5 animate-spin" /> : <ArrowUp className="size-5" />}
          </button>
        )}
      </div>
    </form>
  );
}
