import Link from "next/link";
import { Mark } from "@/components/ui";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-start justify-center px-6">
      <Mark />
      <h1 className="display mt-6 text-4xl">There’s no page here</h1>
      <p className="mt-3 text-lg text-soft">The link may be old, or the address may have a typo.</p>
      <Link href="/chat" className="btn btn-primary mt-6">
        Ask a question
      </Link>
    </main>
  );
}
