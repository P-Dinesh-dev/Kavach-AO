"use client";

import dynamic from "next/dynamic";

// MapLibre needs window, so the map is never rendered on the server.
const IndiaMap = dynamic(() => import("./IndiaMap"), {
  ssr: false,
  loading: () => (
    <div className="kv-inset flex h-[420px] items-center justify-center text-sm text-mute">
      Loading map...
    </div>
  ),
});

export default IndiaMap;
