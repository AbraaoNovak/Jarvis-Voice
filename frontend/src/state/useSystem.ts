import { useEffect, useState } from "react";

export interface GpuInfo {
  name: string;
  memory_used_mib: number;
  memory_total_mib: number;
  utilization_percent: number | null;
}

export const SYSTEM_POLL_MS = 5000;

// Module-level, so the effect below does not restart on every render.
const browserFetch: typeof fetch = (input, init) => window.fetch(input, init);

function isGpu(value: unknown): value is GpuInfo {
  if (typeof value !== "object" || value === null) return false;
  const gpu = value as Record<string, unknown>;
  return (
    typeof gpu.name === "string" &&
    typeof gpu.memory_used_mib === "number" &&
    typeof gpu.memory_total_mib === "number" &&
    (gpu.utilization_percent === null || typeof gpu.utilization_percent === "number")
  );
}

/** GPU usage, polled while the page is visible. null until the first answer or on failure. */
export function useGpus(fetchImpl: typeof fetch = browserFetch): GpuInfo[] | null {
  const [gpus, setGpus] = useState<GpuInfo[] | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      if (document.visibilityState === "hidden") return;
      try {
        const response = await fetchImpl("/api/system", { cache: "no-store" });
        const body: unknown = response.ok ? await response.json() : null;
        const list = (body as { gpus?: unknown } | null)?.gpus;
        if (active) setGpus(Array.isArray(list) ? list.filter(isGpu) : null);
      } catch {
        if (active) setGpus(null);
      }
    };
    void load();
    const timer = setInterval(() => void load(), SYSTEM_POLL_MS);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [fetchImpl]);

  return gpus;
}
