"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getStoredToken } from "@/lib/api";
import { LeafLoader } from "@/components/LeafLoader";
import { useBrand } from "@/lib/useBrand";

export default function HomePage() {
  const router = useRouter();
  const brand = useBrand();
  useEffect(() => {
    router.replace(getStoredToken() ? "/chat" : "/login");
  }, [router]);
  return (
    <main className="grid min-h-dvh place-items-center">
      <LeafLoader label={`Opening ${brand.name}`} />
    </main>
  );
}
