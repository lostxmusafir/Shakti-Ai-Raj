"use client";

import { Suspense, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CornerDownLeft, Upload } from "lucide-react";
import { suggestQuestions } from "@/lib/suggestions";
import { Composer, DropZone, MAX_FILES, UploadList } from "@/components/chat/Composer";
import { ACCEPTED_FILES, useWorkspace } from "@/components/app/workspace";

function Home({ preset, question }: { preset: string | null; question: string | null }) {
  const { files, startChat, uploadFiles } = useWorkspace();
  const [text, setText] = useState(question ?? "");
  const [chosen, setChosen] = useState<string[] | null>(null);
  const input = useRef<HTMLInputElement>(null);

  // Until the person picks, use the file they came from, or their newest readable one.
  const usable = files.filter((file) => file.status !== "error");
  const fallback = usable.find((file) => file.id === preset) ?? usable[0];
  const fileIds = chosen ?? (fallback ? [fallback.id] : []);
  const suggestions = suggestQuestions(files.filter((file) => fileIds.includes(file.id)));

  async function add(incoming: File[]) {
    const saved = await uploadFiles(incoming);
    if (saved.length) setChosen([...(chosen ?? []), ...saved.map((file) => file.id)].slice(0, MAX_FILES));
  }

  return (
    <DropZone onFiles={add} className="h-full overflow-y-auto">
      <div className="mx-auto flex min-h-full w-full max-w-[49rem] flex-col justify-center px-5 py-10 sm:px-8">
        <h1 className="display text-balance text-4xl sm:text-5xl">What do you want to know about your data?</h1>
        <p className="mt-3 max-w-[60ch] text-lg text-soft">
          Ask in English, Hindi or Hinglish. You’ll see each step as it’s worked out, and the checks behind every number.
        </p>
        <UploadList className="mt-6" />
        {files.length === 0 ? (
          <button
            type="button"
            onClick={() => input.current?.click()}
            className="mt-6 flex w-full items-center gap-4 rounded-lg border-2 border-dashed border-brand/50 bg-sheet px-5 py-7 text-left hover:border-brand hover:bg-band/50"
          >
            <Upload className="size-7 shrink-0 text-brand" />
            <span>
              <span className="block text-lg font-medium">Add your first file</span>
              <span className="text-soft">Drop it here or choose one. CSV, Excel or Parquet, up to 50 MB.</span>
            </span>
          </button>
        ) : null}
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPTED_FILES}
          className="sr-only"
          tabIndex={-1}
          aria-label="Upload data"
          onChange={(event) => {
            void add([...(event.target.files ?? [])]);
            event.target.value = "";
          }}
        />
        <div className="mt-6">
          <Composer value={text} onChange={setText} fileIds={fileIds} onFilesChange={setChosen} autoFocus onSend={(value, tier) => startChat(value, fileIds, tier)} />
        </div>
        {suggestions.length ? (
          <section className="mt-8">
            <h2 className="mb-1 text-soft">Or start with one of these</h2>
            <ul className="banded overflow-hidden rounded-lg border border-rule bg-sheet">
              {suggestions.map((item) => (
                <li key={item.prompt}>
                  <button
                    type="button"
                    onClick={() => {
                      setText(item.prompt);
                      document.getElementById("composer")?.focus();
                    }}
                    className="group flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-band"
                  >
                    <span className="min-w-0 flex-1 break-words">{item.title}</span>
                    <CornerDownLeft className="size-4 shrink-0 text-faint opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
    </DropZone>
  );
}

function HomeFromUrl() {
  const params = useSearchParams();
  const file = params.get("file");
  const question = params.get("q");
  // A new link starts a fresh composer instead of keeping the old choice.
  return <Home key={`${file}|${question}`} preset={file} question={question} />;
}

export default function NewQuestionPage() {
  return (
    <Suspense>
      <HomeFromUrl />
    </Suspense>
  );
}
