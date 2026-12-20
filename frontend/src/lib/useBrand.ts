"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { DEFAULT_BRAND, type BrandInfo } from "@/lib/brand";

let cached: BrandInfo | null = null;
let inflight: Promise<BrandInfo> | null = null;

function fetchBrand(): Promise<BrandInfo> {
  if (cached) return Promise.resolve(cached);
  if (!inflight) {
    inflight = api
      .getHealth()
      .then((health) => {
        if (health.brand?.name) {
          cached = { name: health.brand.name, creator: health.brand.creator || DEFAULT_BRAND.creator };
          return cached;
        }
        return DEFAULT_BRAND;
      })
      .catch(() => DEFAULT_BRAND)
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

/** Reads the product name and creator exposed by /api/v1/health (backend identity.py). */
export function useBrand(): BrandInfo {
  const [brand, setBrand] = useState<BrandInfo>(cached ?? DEFAULT_BRAND);
  useEffect(() => {
    let active = true;
    if (!cached) {
      void fetchBrand().then((resolved) => {
        if (active) setBrand(resolved);
      });
    }
    return () => {
      active = false;
    };
  }, []);
  return brand;
}
