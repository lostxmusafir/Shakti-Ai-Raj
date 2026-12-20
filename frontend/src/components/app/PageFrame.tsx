import type { ReactNode } from "react";

export function PageFrame({ title, intro, action, children }: { title: string; intro: string; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-5xl px-5 pb-16 pt-8 sm:px-8 sm:pt-10">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display text-4xl">{title}</h1>
          <p className="mt-2 max-w-[62ch] text-lg text-soft">{intro}</p>
        </div>
        {action}
      </header>
      {children}
    </div>
  );
}
