"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Check, Copy, X } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/cn";
import { copyText } from "@/lib/format";
import { useT } from "@/lib/useLang";

/** Brand mark: a ruled sheet with an auditor's tick. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("size-8", className)} aria-hidden="true">
      <rect width="32" height="32" rx="6" className="fill-[#0b5d3b]" />
      <path d="M7 9h18M7 16h7M7 23h5" stroke="#9fd8ba" strokeWidth="2.5" strokeLinecap="round" />
      <path d="m15 20 4 4 7-10" fill="none" stroke="#f5b83d" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The auditor's tick, drawn by hand when `animate` is set. */
export function Tick({ animate = false, className }: { animate?: boolean; className?: string }) {
  return (
    <svg viewBox="0 0 20 20" className={cn("size-5", className)} aria-hidden="true">
      <path
        d="m4 11 4 4 8-11"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={animate ? "tick-draw" : undefined}
      />
    </svg>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  className,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className={cn(
        "m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg border border-rule bg-sheet p-0 text-ink",
        className,
      )}
    >
      {open ? (
        <div className="p-5">
          <div className="mb-3 flex items-start justify-between gap-4">
            <h2 className="display text-xl">{title}</h2>
            <button type="button" onClick={onClose} className="icon-btn -mr-2 -mt-1.5" aria-label="Close">
              <X className="size-4" />
            </button>
          </div>
          {children}
        </div>
      ) : null}
    </dialog>
  );
}

export function ConfirmDialog({
  open,
  title,
  body,
  action,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  body: string;
  action: string;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  const tr = useT();
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <p className="text-soft">{body}</p>
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" className="btn btn-quiet" onClick={onClose}>
          {tr("keep_it")}
        </button>
        <button
          type="button"
          className="btn btn-danger"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onConfirm();
            } finally {
              setBusy(false);
            }
          }}
        >
          {action}
        </button>
      </div>
    </Modal>
  );
}

export function CopyButton({ text, label = "Copy", className }: { text: string; label?: string; className?: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <button
      type="button"
      className={cn("icon-btn", className)}
      title={copied ? "Copied" : label}
      aria-label={copied ? "Copied" : label}
      onClick={async () => setCopied(await copyText(text))}
    >
      {copied ? <Check className="size-4 text-brand" /> : <Copy className="size-4" />}
    </button>
  );
}

export function ErrorNote({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-alert/40 bg-alert/[0.07] px-4 py-3">
      <p className="min-w-0 flex-1 text-alert">{children}</p>
      {onRetry ? (
        <button type="button" className="btn btn-quiet" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}
