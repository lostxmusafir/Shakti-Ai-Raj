"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronDown, MessageSquareText, Trash2, Upload } from "lucide-react";
import { api, type StoredFile } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatBytes, formatNumber, plural } from "@/lib/format";
import { PageFrame } from "@/components/app/PageFrame";
import { ACCEPTED_FILES, messageOf, useWorkspace } from "@/components/app/workspace";
import { DropZone, UploadList } from "@/components/chat/Composer";
import { ColumnList } from "@/components/ColumnList";
import { DataTable } from "@/components/chat/DataTable";
import { LeafLoader } from "@/components/LeafLoader";
import { ConfirmDialog } from "@/components/ui";
import { useT } from "@/lib/useLang";

const dateText = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

type Preview = Awaited<ReturnType<typeof api.previewFile>>;

/** The column summary, or the first rows themselves; rows are only fetched when asked for. */
function FileDetail({ file, onAsk }: { file: StoredFile; onAsk?: (question: string) => void }) {
  const tr = useT();
  const [view, setView] = useState<"columns" | "rows">("columns");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [failed, setFailed] = useState("");

  async function showRows() {
    setView("rows");
    if (preview) return;
    setFailed("");
    try {
      setPreview(await api.previewFile(file.id));
    } catch (err) {
      setFailed(messageOf(err, "The rows of this file could not be read."));
    }
  }

  return (
    <>
      <div className="flex gap-1 border-b border-rule px-3 py-2">
        <button type="button" aria-pressed={view === "columns"} className={cn("btn px-3", view === "columns" ? "btn-quiet" : "text-soft")} onClick={() => setView("columns")}>
          {tr("columns")}
        </button>
        <button type="button" aria-pressed={view === "rows"} className={cn("btn px-3", view === "rows" ? "btn-quiet" : "text-soft")} onClick={() => void showRows()}>
          {tr("first_rows")}
        </button>
      </div>
      {view === "columns" ? (
        <ColumnList file={file} onAsk={onAsk} />
      ) : preview ? (
        <div className="p-3">
          <DataTable columns={preview.columns.map((name) => ({ key: name, label: name }))} rows={preview.rows} total={preview.total_rows} />
        </div>
      ) : failed ? (
        <p className="p-4 text-alert">{failed}</p>
      ) : (
        <div className="p-4">
          <LeafLoader label="Reading the first rows" />
        </div>
      )}
    </>
  );
}

function FileRow({ file }: { file: StoredFile }) {
  const tr = useT();
  const router = useRouter();
  const { deleteFile, toast } = useWorkspace();
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const profile = file.schema_profile;
  const broken = file.status === "error";
  const columns = profile?.columns ?? [];
  const cells = (profile?.row_count ?? 0) * columns.length;
  const empty = columns.reduce((sum, column) => sum + column.null_count, 0);
  const share = cells ? (empty / cells) * 100 : 0;

  return (
    <li className="bg-sheet">
      <div className="flex items-center gap-1 pr-2 hover:bg-band/50 sm:gap-2 sm:pr-3">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-3 px-4 py-3.5 text-left">
          <ChevronDown className={cn("size-4 shrink-0 text-faint transition-transform", !open && "-rotate-90")} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[17px] font-medium">{file.original_name}</span>
            <span className={cn("figure block text-[15px]", broken ? "text-alert" : "text-soft")}>
              {broken ? "This file could not be read" : `${plural(profile?.row_count ?? 0, "row")}, ${plural(columns.length, "column")}`}
            </span>
          </span>
          <span className="figure hidden w-24 text-right text-[15px] text-soft sm:block">{formatBytes(file.size_bytes)}</span>
          <span className="hidden w-32 text-right text-[15px] text-soft md:block">{dateText(file.created_at)}</span>
        </button>
        {broken ? null : (
          <Link href={`/chat?file=${file.id}`} className="btn btn-quiet px-3">
            <MessageSquareText className="size-4" /> {tr("ask")}
          </Link>
        )}
        <button type="button" className="icon-btn hover:text-alert" aria-label={`Delete ${file.original_name}`} title="Delete file" onClick={() => setConfirming(true)}>
          <Trash2 className="size-4" />
        </button>
      </div>
      {open ? (
        <div className="border-t border-rule">
          {cells ? (
            <p className="border-b border-rule px-4 py-3 text-soft">
              {empty
                ? `${plural(empty, "empty cell")}, ${share < 0.1 ? "under 0.1" : share.toFixed(1)}% of the file.`
                : "Every cell is filled in."}
              {(profile?.sheets?.length ?? 0) > 1 ? ` ${formatNumber(profile!.sheets!.length)} sheets: ${profile!.sheets!.join(", ")}.` : ""}
            </p>
          ) : null}
          <FileDetail file={file} onAsk={broken ? undefined : (question) => router.push(`/chat?file=${file.id}&q=${encodeURIComponent(question)}`)} />
        </div>
      ) : null}
      <ConfirmDialog
        open={confirming}
        title="Delete this file?"
        body={`“${file.original_name}” will be removed for good. Answers already given stay in your chats.`}
        action="Delete file"
        onClose={() => setConfirming(false)}
        onConfirm={async () => {
          try {
            await deleteFile(file.id);
            toast("File deleted");
          } catch (err) {
            toast(messageOf(err, "The file was not deleted."), "bad");
            setConfirming(false);
          }
        }}
      />
    </li>
  );
}

export default function FilesPage() {
  const tr = useT();
  const { files, uploadFiles, toast } = useWorkspace();
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const shown = files.filter((file) => file.original_name.toLowerCase().includes(query.trim().toLowerCase()));

  async function loadSample() {
    try {
      const resp = await fetch("/samples/sample_sales.csv");
      if (!resp.ok) throw new Error("Sample file could not be loaded.");
      const blob = await resp.blob();
      const sampleFile = new File([blob], "sample_sales.csv", { type: "text/csv" });
      await uploadFiles([sampleFile]);
    } catch (err) {
      toast(messageOf(err, "Sample file could not be loaded."), "bad");
    }
  }

  return (
    <DropZone onFiles={(incoming) => void uploadFiles(incoming)} className="h-full overflow-y-auto">
      <PageFrame
        title={tr("data")}
        intro={tr("data_intro")}
        action={
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-quiet" onClick={() => void loadSample()}>
              {tr("sample")}
            </button>
            <button type="button" className="btn btn-primary" onClick={() => input.current?.click()}>
              <Upload className="size-4" /> {tr("upload")}
            </button>
          </div>
        }
      >
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPTED_FILES}
          className="sr-only"
          tabIndex={-1}
          aria-label="Upload files"
          onChange={(event) => {
            void uploadFiles([...(event.target.files ?? [])]);
            event.target.value = "";
          }}
        />
        <UploadList className="mb-4" />
        {files.length > 5 ? (
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find a file" aria-label="Find a file" className="field mb-4 max-w-xs" />
        ) : null}
        {files.length ? (
          <ul className="divide-y divide-rule overflow-hidden rounded-lg border border-rule">
            {shown.map((file) => (
              <FileRow key={file.id} file={file} />
            ))}
          </ul>
        ) : (
          <button type="button" onClick={() => input.current?.click()} className="flex w-full flex-col items-start gap-1 rounded-lg border-2 border-dashed border-brand/50 bg-sheet px-6 py-12 text-left hover:border-brand">
            <span className="text-xl font-medium">{tr("first_file")}</span>
            <span className="text-soft">{tr("drop_hint")}</span>
          </button>
        )}
        {files.length && !shown.length ? <p className="text-soft">No file matches “{query.trim()}”.</p> : null}
      </PageFrame>
    </DropZone>
  );
}
