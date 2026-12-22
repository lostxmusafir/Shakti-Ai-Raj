"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, LoaderCircle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useBrand } from "@/lib/useBrand";
import { Mark, Tick } from "@/components/ui";

const EXAMPLE: [string, string, string][] = [
  ["Read the question", "Total sales by region, highest first", "0.1 s"],
  ["Opened the data", "sales.csv: 12,480 rows, 9 columns", "0.2 s"],
  ["Chose the calculation", "Add up Amount for each Region", "0.4 s"],
  ["Ran the query", "4 rows came back", "0.1 s"],
  ["Recounted the totals", "Both counts agree", "0.1 s"],
];

function ExampleSheet() {
  return (
    <figure className="w-full max-w-lg">
      <div className="overflow-hidden rounded-lg border border-rule bg-sheet">
        <p className="display border-b border-rule px-5 py-4 text-2xl">Which region sold the most?</p>
        <ol className="banded">
          {EXAMPLE.map(([title, detail, time], index) => (
            <li key={title} className="row-in flex gap-3 px-5 py-2.5" style={{ animationDelay: `${300 + index * 260}ms` }}>
              <Tick className="mt-0.5 shrink-0 text-brand" />
              <div className="min-w-0 flex-1">
                <p>{title}</p>
                <p className="text-[15px] text-soft">{detail}</p>
              </div>
              <span className="figure text-[15px] text-faint">{time}</span>
            </li>
          ))}
        </ol>
        <div className="row-in border-t border-rule px-5 py-5" style={{ animationDelay: "1700ms" }}>
          <p className="text-soft">West, total sales</p>
          <p className="figure mt-1 inline-block border-b-[3px] border-double border-ink pb-1 text-5xl font-semibold leading-none">418,250</p>
        </div>
      </div>
      <figcaption className="mt-3 text-[15px] text-faint">An example. Your own data gets the same treatment.</figcaption>
    </figure>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const brand = useBrand();
  const [creating, setCreating] = useState(false);
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [devRoles, setDevRoles] = useState<string[]>([]);

  useEffect(() => {
    api.devQuickLoginRoles().then(setDevRoles);
  }, []);

  async function quickSignIn(role: string) {
    setBusy(true);
    setError(null);
    try {
      await api.devQuickLogin(role);
      router.replace("/chat");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed. Try again.");
      setBusy(false);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email")).trim();
    const password = String(data.get("password"));
    setBusy(true);
    setError(null);
    try {
      if (creating) await api.register({ email, password, name: String(data.get("name")).trim() });
      await api.login(email, password);
      router.replace("/chat");
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "That email and password don’t match. Check both and try again."
          : err instanceof Error
            ? err.message
            : "Sign-in failed. Try again.",
      );
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(26rem,5fr)_7fr]">
      <section className="flex flex-col justify-center bg-sheet px-6 py-10 sm:px-12 lg:border-r lg:border-rule">
        <div className="mx-auto w-full max-w-sm">
          <div className="flex items-center gap-3">
            <Mark className="size-9" />
            <span className="display text-xl">{brand.name}</span>
          </div>
          <h1 className="display mt-10 text-4xl">{creating ? "Create your account" : "Sign in"}</h1>
          <p className="mt-2 text-soft">
            {creating ? "You’ll have your own chats and data." : "Ask your spreadsheets a question and see how the answer was worked out."}
          </p>
          <form onSubmit={onSubmit} className="mt-7 space-y-4">
            {creating ? (
              <label className="block">
                <span className="mb-1 block font-medium">Name</span>
                <input name="name" required maxLength={80} autoComplete="name" className="field" />
              </label>
            ) : null}
            <label className="block">
              <span className="mb-1 block font-medium">Email</span>
              <input name="email" type="email" required autoComplete="username" className="field" />
            </label>
            <div>
              <label htmlFor="password" className="mb-1 block font-medium">
                Password
              </label>
              <div className="relative">
                <input
                  id="password"
                  name="password"
                  type={visible ? "text" : "password"}
                  required
                  minLength={creating ? 8 : undefined}
                  maxLength={72}
                  autoComplete={creating ? "new-password" : "current-password"}
                  aria-describedby={creating ? "password-hint" : undefined}
                  className="field pr-11"
                />
                <button type="button" className="icon-btn absolute right-1 top-1" aria-label={visible ? "Hide password" : "Show password"} onClick={() => setVisible(!visible)}>
                  {visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
              {creating ? (
                <p id="password-hint" className="mt-1 text-[15px] text-faint">
                  At least 8 characters.
                </p>
              ) : null}
            </div>
            {error ? (
              <p role="alert" className="text-alert">
                {error}
              </p>
            ) : null}
            <button type="submit" disabled={busy} className="btn btn-primary h-11 w-full text-base">
              {busy ? <LoaderCircle className="size-4 animate-spin" /> : null}
              {creating ? "Create account" : "Sign in"}
            </button>
          </form>
          {devRoles.length && !creating ? (
            <div className="mt-6 rounded-lg border border-rule p-3">
              <p className="text-[15px] text-faint">Development only: sign in as a demo account</p>
              <div className="mt-2 grid grid-cols-2 gap-2">
                {devRoles.map((role) => (
                  <button key={role} type="button" disabled={busy} className="btn h-10 border border-rule capitalize" onClick={() => quickSignIn(role)}>
                    {role.replace("_", " ")}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
          <p className="mt-6 text-soft">
            {creating ? "Already have an account?" : "New here?"}{" "}
            <button
              type="button"
              className="font-medium text-brand underline-offset-4 hover:underline"
              onClick={() => {
                setCreating(!creating);
                setError(null);
              }}
            >
              {creating ? "Sign in" : "Create an account"}
            </button>
          </p>
        </div>
      </section>
      <section className="hidden items-center justify-center px-12 py-10 lg:flex">
        <ExampleSheet />
      </section>
    </main>
  );
}
