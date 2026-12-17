"use client";

import dynamic from "next/dynamic";

// MapLibre needs window, so the map is never rendered on the server.
const IndiaMap = dynamic(() => import("./IndiaMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-[420px] items-center justify-center rounded border border-slate-200 bg-slate-100 text-sm text-slate-500">
      Loading map...
    </div>
  ),
});

export default IndiaMap;
