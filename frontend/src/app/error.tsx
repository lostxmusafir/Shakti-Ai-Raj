"use client";

import { ErrorNote } from "@/components/ui";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center px-6">
      <h1 className="display mb-4 text-4xl">This page stopped working</h1>
      <ErrorNote onRetry={reset}>{error.message || "Something on this page failed."}</ErrorNote>
    </main>
  );
}
