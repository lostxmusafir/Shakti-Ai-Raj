"use client";

import { useRef, useState } from "react";
import type { PendingInterruptPayload } from "@/lib/api";
import { cn } from "@/lib/cn";
import { canTriggerInterruptAction, shouldRenderInlineCancel, validateFreeTextInput } from "@/lib/interrupt";
import { messageOf } from "@/components/app/workspace";

/** The analyst needs one detail before it can go on. */
export function Clarify({
  interrupt,
  submitting,
  onSubmit,
  onCancel,
}: {
  interrupt: PendingInterruptPayload;
  submitting: boolean;
  onSubmit: (response: string) => Promise<void>;
  onCancel: () => Promise<void>;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const lock = useRef(false);
  const options = interrupt.options ?? [];

  async function act(action: () => Promise<void>) {
    if (!canTriggerInterruptAction({ submitting, isDone: false, actionLocked: lock.current })) return;
    lock.current = true;
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(messageOf(err, "Your answer was not sent. Try again."));
    } finally {
      lock.current = false;
    }
  }

  return (
    <section role="group" aria-label="The analyst has a question" aria-busy={submitting} className="rounded-xl border border-live bg-sheet p-5">
      <h3 className="text-lg font-medium leading-snug">{interrupt.question}</h3>
      {interrupt.type === "free_text" ? (
        <form
          className="mt-4 flex flex-wrap gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            const checked = validateFreeTextInput(text);
            if (checked.valid) void act(() => onSubmit(checked.value));
            else setError(checked.error);
          }}
        >
          <input
            autoFocus
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={interrupt.placeholder || "Type your answer"}
            aria-label={interrupt.question}
            disabled={submitting}
            className="field min-w-0 flex-1 basis-56"
          />
          <button type="submit" className="btn btn-primary h-11" disabled={submitting}>
            Continue
          </button>
        </form>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          {options.map((option) => (
            <button
              key={option.id}
              type="button"
              disabled={submitting}
              onClick={() => void act(() => onSubmit(option.id))}
              className={cn("btn min-h-10 whitespace-normal text-left", option.id === "approve" ? "btn-primary" : "btn-quiet")}
            >
              {option.label}
            </button>
          ))}
        </div>
      )}
      {shouldRenderInlineCancel({ type: interrupt.type, hasCancelHandler: true, options }) ? (
        <button type="button" disabled={submitting} onClick={() => void act(onCancel)} className="mt-3 text-soft underline-offset-4 hover:text-ink hover:underline disabled:opacity-50">
          Stop this question instead
        </button>
      ) : null}
      {error ? (
        <p role="alert" className="mt-3 text-alert">
          {error}
        </p>
      ) : null}
    </section>
  );
}
