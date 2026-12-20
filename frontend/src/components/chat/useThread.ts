"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type ActivityStep, type ChatMessage, type PendingInterruptPayload } from "@/lib/api";
import { classifyPollStatus, resolveInterruptOutcome, shouldRetryPoll } from "@/lib/interrupt";
import { messageOf, type Tier } from "@/components/app/workspace";

/** The answer currently being worked on. */
export interface Run {
  analysisId: string | null;
  steps: ActivityStep[];
  text: string;
  startedAt: number;
  interrupt: PendingInterruptPayload | null;
  /** An answer to the clarification is on its way. */
  resuming: boolean;
  stopping: boolean;
}

export type RunNotice = { kind: "failed" | "cancelled"; text: string; steps: ActivityStep[] };

const TERMINAL = new Set(["analysis.completed", "analysis.failed", "analysis.cancelled", "analysis.interrupted"]);
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const newRun = (analysisId: string | null): Run => ({
  analysisId,
  steps: [],
  text: "",
  startedAt: Date.now(),
  interrupt: null,
  resuming: false,
  stopping: false,
});

function upsertStep(steps: ActivityStep[], step: ActivityStep): ActivityStep[] {
  const index = steps.findIndex((item) => item.key === step.key);
  if (index < 0) return [...steps, step];
  return steps.map((item, position) => (position === index ? step : item));
}

export function useThread(chatId: string, onSettled: () => void) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<{ text: string; missing: boolean } | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [notice, setNotice] = useState<RunNotice | null>(null);
  const follower = useRef<AbortController | null>(null);
  const stepsRef = useRef<ActivityStep[]>([]);
  const settledRef = useRef(onSettled);
  useEffect(() => {
    settledRef.current = onSettled;
  }, [onSettled]);

  const patchRun = useCallback((change: Partial<Run> | ((run: Run) => Partial<Run>)) => {
    setRun((current) => (current ? { ...current, ...(typeof change === "function" ? change(current) : change) } : current));
  }, []);

  /** The run is over: show what was saved, plus a note if it did not end in an answer. */
  const settle = useCallback(
    async (ending: RunNotice | null) => {
      follower.current?.abort();
      follower.current = null;
      let saved: ChatMessage[] | null = null;
      for (let attempt = 0; attempt < 3 && !saved; attempt += 1) {
        try {
          saved = await api.getMessages(chatId);
        } catch {
          await pause(400 * (attempt + 1));
        }
      }
      if (saved) setMessages(saved);
      // A failure the server saved as a message already explains itself.
      const explained = saved?.at(-1)?.role === "assistant";
      setNotice(
        saved
          ? explained
            ? null
            : ending
          : { kind: "failed", text: "The answer is ready but could not be loaded. Refresh the page.", steps: [] },
      );
      setRun(null);
      settledRef.current();
    },
    [chatId],
  );

  /** Follow live events, reconnecting as needed, until the run ends or pauses. */
  const follow = useCallback(
    async (analysisId: string, resumedFrom?: string) => {
      follower.current?.abort();
      const controller = new AbortController();
      follower.current = controller;
      const { signal } = controller;
      let failures = 0;

      while (!signal.aborted) {
        let ending: { type: string; data: any } | null = null;
        try {
          // The server replays the run from its start on every connection.
          let fresh = true;
          await api.streamEvents(
            analysisId,
            (type, data) => {
              if (signal.aborted) return;
              if (fresh) {
                fresh = false;
                patchRun({ text: "" });
              }
              if (type === "analysis.step") {
                stepsRef.current = upsertStep(stepsRef.current, data);
                patchRun({ steps: stepsRef.current });
              } else if (type === "assistant.delta") {
                patchRun((current) => ({ text: current.text + (data.delta ?? "") }));
              } else if (TERMINAL.has(type)) {
                ending = { type, data };
              }
            },
            signal,
          );
          failures = 0;
        } catch (err) {
          if (signal.aborted) return;
          failures += 1;
          if (!shouldRetryPoll(err instanceof ApiError ? err.status : null, failures, 6)) {
            await settle({
              kind: "failed",
              text: messageOf(err, "The connection to the analysis was lost. Refresh to check for an answer."),
              steps: stepsRef.current,
            });
            return;
          }
        }
        if (signal.aborted) return;

        // TypeScript cannot see the assignment made inside the callback above.
        let outcome = ending as { type: string; data: any } | null;
        if (!outcome) {
          // Stream closed without an ending: ask for the stored status.
          try {
            const stored = await api.getAnalysis(analysisId);
            const kind = classifyPollStatus(stored.status);
            if (kind !== "active") {
              outcome = { type: `analysis.${kind}`, data: { interrupt: stored.pending_interrupt, error: stored.error } };
            }
          } catch {
            /* try again below */
          }
        }
        if (signal.aborted) return;
        if (outcome?.type === "analysis.interrupted") {
          const interrupt = outcome.data.interrupt as PendingInterruptPayload | null;
          if (interrupt && interrupt.interrupt_id !== resumedFrom) {
            patchRun({ interrupt, resuming: false });
            return;
          }
          // Still the question just answered: the resumed run has not opened its stream yet.
        } else if (outcome) {
          await settle(
            outcome.type === "analysis.completed"
              ? null
              : outcome.type === "analysis.cancelled"
                ? { kind: "cancelled", text: "You stopped this answer.", steps: stepsRef.current }
                : { kind: "failed", text: outcome.data.error || "This question could not be answered.", steps: stepsRef.current },
          );
          return;
        }
        await pause(Math.min(4000, 400 * 2 ** failures));
      }
    },
    [patchRun, settle],
  );

  const load = useCallback(async () => {
    try {
      const [saved, pending, active] = await Promise.all([
        api.getMessages(chatId),
        api.getPendingInterrupt(chatId),
        api.getActiveAnalysis(chatId),
      ]);
      setMessages(saved);
      setLoadError(null);
      if (pending.pending && pending.analysis_id && pending.interrupt) {
        const { analysis_id: id, interrupt } = pending;
        const stored = await api.getAnalysis(id).catch(() => null);
        stepsRef.current = stored?.activity ?? [];
        setRun({ ...newRun(id), interrupt, steps: stepsRef.current });
      } else if (active.analysis_id) {
        // Rejoin work that started before this page opened.
        stepsRef.current = [];
        const asked = saved.findLast((message) => message.role === "user");
        setRun({ ...newRun(active.analysis_id), startedAt: asked ? Date.parse(asked.created_at) : Date.now() });
        void follow(active.analysis_id);
      }
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      if (status !== 401) {
        setLoadError({ text: messageOf(err, "This chat could not be loaded."), missing: status === 404 || status === 403 });
      }
    }
    setLoading(false);
  }, [chatId, follow]);

  useEffect(() => {
    // State is only set after the requests settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
    return () => follower.current?.abort();
  }, [load]);

  /** Rejects, leaving the thread unchanged, when the question was not accepted. */
  const send = useCallback(
    async (content: string, fileIds: string[], tier: Tier, skipRewrite = false) => {
      const draft: ChatMessage = {
        id: `draft-${crypto.randomUUID()}`,
        chat_id: chatId,
        role: "user",
        content,
        attachments: fileIds,
        created_at: new Date().toISOString(),
      };
      stepsRef.current = [];
      setNotice(null);
      setMessages((list) => [...list, draft]);
      setRun(newRun(null));
      try {
        const accepted = await api.sendMessage(chatId, content, fileIds, tier, skipRewrite);
        setMessages((list) => list.map((item) => (item.id === draft.id ? { ...item, id: accepted.message_id } : item)));
        patchRun({ analysisId: accepted.analysis_id });
        void follow(accepted.analysis_id);
      } catch (err) {
        setMessages((list) => list.filter((item) => item.id !== draft.id));
        setRun(null);
        throw err;
      }
    },
    [chatId, follow, patchRun],
  );

  const answerInterrupt = useCallback(
    async (response: string) => {
      if (!run?.analysisId || !run.interrupt) return;
      const { analysisId, interrupt } = run;
      patchRun({ resuming: true });
      void follow(analysisId, interrupt.interrupt_id);
      try {
        const reply = await api.resumeAnalysis(analysisId, interrupt.interrupt_id, response);
        const outcome = resolveInterruptOutcome(reply);
        if (outcome.kind === "next_interrupt") {
          follower.current?.abort();
          patchRun({ interrupt: outcome.interrupt as PendingInterruptPayload, resuming: false });
        } else if (outcome.kind === "keep_interrupt") {
          patchRun({ resuming: false });
        } else if (outcome.kind === "cancelled") {
          await settle({ kind: "cancelled", text: "You stopped this answer.", steps: stepsRef.current });
        } else {
          await settle(
            outcome.kind === "failed"
              ? { kind: "failed", text: reply.error || "This question could not be answered.", steps: stepsRef.current }
              : null,
          );
        }
      } catch (err) {
        follower.current?.abort();
        patchRun({ resuming: false });
        throw err;
      }
    },
    [run, follow, patchRun, settle],
  );

  const stop = useCallback(async () => {
    if (!run?.analysisId) return;
    patchRun({ stopping: true });
    try {
      await api.cancelAnalysis(run.analysisId);
      await settle({ kind: "cancelled", text: "You stopped this answer.", steps: stepsRef.current });
    } catch (err) {
      patchRun({ stopping: false });
      throw err;
    }
  }, [run, patchRun, settle]);

  const retryLoad = useCallback(() => {
    setLoading(true);
    void load();
  }, [load]);

  return { messages, loading, loadError, run, notice, send, stop, answerInterrupt, retryLoad };
}
