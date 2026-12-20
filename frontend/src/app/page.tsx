"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { LeafLoader } from "@/components/LeafLoader";
import { useBrand } from "@/lib/useBrand";

export default function HomePage() {
  const router = useRouter();
  const brand = useBrand();
  useEffect(() => {
    let active = true;
    api
      .getMe()
      .then(() => {
        if (active) router.replace("/chat");
      })
      .catch(() => {
        if (active) router.replace("/login");
      });
    return () => {
      active = false;
    };
  }, [router]);
  return (
    <main className="grid min-h-dvh place-items-center">
      <LeafLoader label={`Opening ${brand.name}`} />
    </main>
  );
}
