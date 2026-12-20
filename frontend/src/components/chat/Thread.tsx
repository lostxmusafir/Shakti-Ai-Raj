"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, CircleAlert, FileSpreadsheet, FileText, PanelRight, Pencil, Trash2, X } from "lucide-react";
import type { ChatMessage } from "@/lib/api";
import { parseAnswer } from "@/lib/answer";
import { cn } from "@/lib/cn";
import { downloadText, formatNumber, plural } from "@/lib/format";
import { suggestQuestions } from "@/lib/suggestions";
import { useBrand } from "@/lib/useBrand";
import { messageOf, useWorkspace, type Tier } from "@/components/app/workspace";
import { Answer } from "@/components/chat/Answer";
import { Clarify } from "@/components/chat/Clarify";
import { Composer, DropZone, MAX_FILES, UploadList } from "@/components/chat/Composer";
import { Markdown } from "@/components/chat/Markdown";
import { useThread } from "@/components/chat/useThread";
import { FinishedSheet, LiveSheet, WorkingLine } from "@/components/chat/WorkingSheet";
import { ColumnList } from "@/components/ColumnList";
import { ConfirmDialog, ErrorNote } from "@/components/ui";
import { LeafLoader } from "@/components/LeafLoader";

const attached = (message?: ChatMessage) => message?.attachments ?? message?.file_ids ?? [];

function Question({ message, onEdit }: { message: ChatMessage; onEdit: () => void }) {
  const { files } = useWorkspace();
  const names = attached(message).map((id) => files.find((file) => file.id === id)?.original_name ?? "A deleted file");
  return (
    <header className="group flex items-start justify-end gap-1">
      <div className="order-2 min-w-0 max-w-[85%] rounded-2xl rounded-br-md bg-band px-4 py-2.5">
        <h2 className="whitespace-pre-wrap break-words text-[17px]">{message.content}</h2>
        {names.length ? (
          <p className="mt-1 flex items-start gap-1.5 text-sm text-soft">
            <FileSpreadsheet className="mt-0.5 size-4 shrink-0" />
            <span className="min-w-0 break-words">{names.join(", ")}</span>
          </p>
        ) : null}
      </div>
      <button type="button" className="icon-btn opacity-0 focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100" title="Edit and ask again" aria-label="Edit and ask again" onClick={onEdit}>
        <Pencil className="size-4" />
      </button>
    </header>
  );
}

function DataPanel({ fileIds, onAsk, onClose }: { fileIds: string[]; onAsk: (question: string) => void; onClose: () => void }) {
  const { files } = useWorkspace();
  const [picked, setPicked] = useState<string | null>(null);
  const used = files.filter((file) => fileIds.includes(file.id));
  const file = used.find((item) => item.id === picked) ?? used[0];
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-rule pl-4 pr-2">
        <h2 className="font-medium">Data in use</h2>
        <button type="button" className="icon-btn" aria-label="Close data panel" onClick={onClose}>
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {file ? (
          <>
            <div className="border-b border-rule px-4 py-3">
              {used.length > 1 ? (
                <select value={file.id} onChange={(event) => setPicked(event.target.value)} aria-label="File" className="field h-9">
                  {used.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.original_name}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="break-words font-medium">{file.original_name}</p>
              )}
              <p className="figure mt-1 text-[15px] text-soft">
                {plural(file.schema_profile?.row_count ?? 0, "row")}, {plural(file.schema_profile?.columns?.length ?? 0, "column")}
              </p>
            </div>
            <ColumnList key={file.id} file={file} onAsk={onAsk} />
          </>
        ) : (
          <p className="p-4 text-soft">Add data to your question to see its columns here.</p>
        )}
      </div>
    </div>
  );
}

function toMarkdown(title: string, messages: ChatMessage[]): string {
  const parts = messages.map((message) => {
    if (message.role === "user") return `## ${message.content.replace(/\s*\n\s*/g, " ")}`;
    const sql = message.metadata?.activity?.findLast((step) => step.data?.sql)?.data?.sql;
    const { narrative } = parseAnswer(message.content);
    const verdict = message.metadata?.verification?.passed;
    return [
      narrative || message.content,
      verdict === true ? "Checks: passed" : verdict === false ? "Checks: failed. Treat these numbers as provisional." : "",
      sql ? `\`\`\`sql\n${sql}\n\`\`\`` : "",
    ]
      .filter(Boolean)
      .join("\n\n");
  });
  return `# ${title}\n\n${parts.join("\n\n")}\n`;
}

export function Thread({ chatId }: { chatId: string }) {
  const router = useRouter();
  const { chats, files, refreshChats, uploadFiles, deleteChat, toast } = useWorkspace();
  const brand = useBrand();
  const { messages, loading, loadError, run, notice, send, stop, answerInterrupt, retryLoad } = useThread(chatId, refreshChats);
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState<string[] | null>(null);
  const [panel, setPanel] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [atEnd, setAtEnd] = useState(true);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);

  const title = chats.find((chat) => chat.id === chatId)?.title ?? "Chat";
  const lastAsked = messages.findLast((message) => message.role === "user");
  // Keep using the previous question's data until the person changes it.
  const fileIds = (chosen ?? attached(lastAsked)).filter((id) => files.some((file) => file.id === id));
  const suggestions = suggestQuestions(
    files.filter((file) => fileIds.includes(file.id)),
    messages.filter((message) => message.role === "user").map((message) => message.content),
  ).slice(0, 3);

  // Follow the work as it streams in, unless the person scrolled up. Once the answer
  // is there, start reading from its question instead of from the end.
  const answered = !run && messages.at(-1)?.role === "assistant";
  useLayoutEffect(() => {
    const element = scroller.current;
    if (!element || !pinned.current) return;
    const asked = answered ? [...element.querySelectorAll<HTMLElement>("[data-question]")].at(-1) : undefined;
    element.scrollTop = asked ? asked.offsetTop : element.scrollHeight;
  }, [messages, run, notice, loading, answered]);

  useEffect(() => {
    document.title = `${title} | ${brand.name}`;
  }, [title, brand.name]);

  useEffect(() => {
    if (!panel) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPanel(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [panel]);

  const toEnd = useCallback(() => {
    pinned.current = true;
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, []);

  const ask = useCallback(
    async (question: string, ids: string[], tier: Tier, skipRewrite = false) => {
      pinned.current = true;
      await send(question, ids, tier, skipRewrite);
    },
    [send],
  );

  const prefill = useCallback((question: string) => {
    setText(question);
    document.getElementById("composer")?.focus();
  }, []);

  const askAgain = async (question: ChatMessage, skipRewrite = false) => {
    try {
      await ask(
        question.content,
        attached(question).filter((id) => files.some((file) => file.id === id)),
        localStorage.getItem("analyst-tier") === "pro" ? "pro" : "low",
        skipRewrite,
      );
    } catch (err) {
      toast(messageOf(err, "Your question was not sent. Try again."), "bad");
    }
  };

  const halt = async () => {
    try {
      await stop();
    } catch (err) {
      toast(messageOf(err, "The analysis could not be stopped. Try again."), "bad");
    }
  };

  if (loading) {
    return (
      <div className="grid h-full place-items-center">
        <LeafLoader label="Opening this chat" />
      </div>
    );
  }
  if (loadError) {
    return (
      <div className="mx-auto max-w-xl px-6 pt-24">
        <h1 className="display mb-4 text-3xl">{loadError.missing ? "This chat isn’t here" : "This chat didn’t load"}</h1>
        {loadError.missing ? (
          <>
            <p className="mb-5 text-soft">It may have been deleted, or it belongs to someone else.</p>
            <Link href="/chat" className="btn btn-primary">
              Ask a new question
            </Link>
          </>
        ) : (
          <ErrorNote onRetry={retryLoad}>{loadError.text}</ErrorNote>
        )}
      </div>
    );
  }

  const busy = run !== null;

  return (
    <DropZone
      className="flex h-full"
      onFiles={async (incoming) => {
        const saved = await uploadFiles(incoming);
        if (saved.length) setChosen([...fileIds, ...saved.map((file) => file.id)].slice(0, MAX_FILES));
      }}
    >
      <div className="relative flex min-w-0 flex-1 flex-col">
        <div className="flex h-14 shrink-0 items-center gap-1 border-b border-rule px-4 sm:px-6">
          <h1 className="min-w-0 flex-1 truncate font-medium" title={title}>
            {title}
          </h1>
          {busy ? (
            <span className="mr-1 shrink-0 rounded-md bg-band px-2 py-0.5 text-sm text-soft">{run.interrupt && !run.resuming ? "Needs your answer" : "Working"}</span>
          ) : null}
          <button
            type="button"
            className="icon-btn"
            title="Download this chat"
            aria-label="Download this chat"
            disabled={!messages.length}
            onClick={() => downloadText(`${title.replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 60) || "chat"}.md`, toMarkdown(title, messages), "text/markdown")}
          >
            <FileText className="size-4" />
          </button>
          <button type="button" className="icon-btn hover:text-alert" title="Delete this chat" aria-label="Delete this chat" onClick={() => setDeleting(true)}>
            <Trash2 className="size-4" />
          </button>
          <button type="button" className={cn("icon-btn", panel && "bg-band text-ink")} title="Data in use" aria-label="Data in use" aria-pressed={panel} onClick={() => setPanel(!panel)}>
            <PanelRight className="size-4" />
          </button>
        </div>

        <div
          ref={scroller}
          onScroll={(event) => {
            const element = event.currentTarget;
            const near = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
            pinned.current = near;
            setAtEnd(near);
          }}
          className="relative min-h-0 flex-1 overflow-y-auto overflow-x-hidden [container-type:inline-size]"
        >
          <div className="mx-auto w-full max-w-[49rem] px-4 pb-10 sm:px-8">
            {messages.map((message, index) => {
              if (message.role === "user") {
                return (
                  <div key={message.id} data-question className={cn("pt-8", index > 0 && "mt-2")}>
                    <Question message={message} onEdit={() => prefill(message.content)} />
                    {messages[index + 1]?.role !== "assistant" && !(index === messages.length - 1 && (run || notice)) ? (
                      <p className="mt-4 text-soft">
                        This question was stopped before it had an answer.{" "}
                        <button type="button" disabled={busy} onClick={() => void askAgain(message)} className="text-brand underline-offset-4 hover:underline disabled:opacity-50">
                          Ask it again
                        </button>
                      </p>
                    ) : null}
                  </div>
                );
              }
              const asked = messages.slice(0, index).findLast((item) => item.role === "user");
              return (
                <div key={message.id} className="mt-5">
                  <Answer
                    message={message}
                    busy={busy}
                    askedText={asked?.content}
                    onAskAgain={asked ? () => void askAgain(asked) : undefined}
                    onReaskVerbatim={asked ? () => void askAgain(asked, true) : undefined}
                  />
                </div>
              );
            })}

            {run ? (
              <div className="mt-5 space-y-5">
                <LiveSheet steps={run.steps} />
                {run.interrupt && !run.resuming ? (
                  <Clarify key={run.interrupt.interrupt_id} interrupt={run.interrupt} submitting={run.stopping} onSubmit={answerInterrupt} onCancel={stop} />
                ) : null}
                {run.text ? <Markdown content={run.text} /> : null}
                <WorkingLine steps={run.steps} startedAt={run.startedAt} paused={Boolean(run.interrupt) && !run.resuming} stopping={run.stopping} />
              </div>
            ) : null}

            {notice ? (
              <div className="mt-5 space-y-4">
                <FinishedSheet steps={notice.steps} stopped={notice.kind === "cancelled"} />
                {notice.kind === "failed" ? (
                  <ErrorNote onRetry={lastAsked ? () => void askAgain(lastAsked) : undefined}>{notice.text}</ErrorNote>
                ) : (
                  <p className="flex items-center gap-2 text-soft">
                    <CircleAlert className="size-4" /> {notice.text}
                  </p>
                )}
              </div>
            ) : null}

            {!busy && messages.length > 0 && suggestions.length ? (
              <div className="mt-6">
                <h3 className="text-soft">Ask next</h3>
                <ul>
                  {suggestions.map((item) => (
                    <li key={item.prompt}>
                      <button type="button" onClick={() => prefill(item.prompt)} className="py-1 text-left text-brand underline-offset-4 hover:underline">
                        {item.title}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>

        <div className="relative shrink-0 px-4 pb-4 sm:pl-8 sm:pr-[42px]">
          {!atEnd ? (
            <button type="button" onClick={toEnd} title="Go to the end" aria-label="Go to the end" className="icon-btn absolute -top-11 left-1/2 -translate-x-1/2 border border-rule bg-sheet shadow-md shadow-ink/10">
              <ArrowDown className="size-4" />
            </button>
          ) : null}
          <div className="mx-auto max-w-[45rem]">
            <UploadList className="mb-2" />
            <Composer
              value={text}
              onChange={setText}
              fileIds={fileIds}
              onFilesChange={setChosen}
              running={busy}
              blocked={run?.interrupt && !run.resuming ? "Answer the question above to continue" : undefined}
              onStop={run?.analysisId && !run.stopping ? () => void halt() : undefined}
              onSend={(question, tier) => ask(question, fileIds, tier)}
              placeholder={`Ask a follow-up${files.length && !fileIds.length ? `, or add one of your ${formatNumber(files.length)} files` : ""}`}
            />
          </div>
        </div>
      </div>

      {panel ? (
        <>
          <button type="button" aria-label="Close data panel" className="fixed inset-0 z-30 bg-ink/40 xl:hidden" onClick={() => setPanel(false)} />
          <aside className="fixed inset-y-0 right-0 z-40 w-[min(22rem,90vw)] border-l border-rule bg-sheet xl:static xl:z-auto xl:shrink-0">
            <DataPanel
              fileIds={fileIds}
              onClose={() => setPanel(false)}
              onAsk={(value) => {
                prefill(value);
                if (window.innerWidth < 1280) setPanel(false);
              }}
            />
          </aside>
        </>
      ) : null}
      <ConfirmDialog
        open={deleting}
        title="Delete this chat?"
        body={`“${title}” and its answers will be removed. Your data files stay.`}
        action="Delete chat"
        onClose={() => setDeleting(false)}
        onConfirm={async () => {
          try {
            await deleteChat(chatId);
            toast("Chat deleted");
            router.push("/chat");
          } catch (err) {
            toast(messageOf(err, "The chat was not deleted."), "bad");
            setDeleting(false);
          }
        }}
      />
    </DropZone>
  );
}
