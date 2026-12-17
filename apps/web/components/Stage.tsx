"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/**
 * Re-mounts on every route change so the page's blocks arrive like the reference screens
 * (rise out of a blur, staggered) while a sheen sweeps across. CSS in globals.css (.kv-stage, .kv-sheen).
 */
export default function Stage({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <>
      <div key={pathname} className="kv-stage">
        {children}
      </div>
      <div key={`sheen-${pathname}`} className="kv-sheen" aria-hidden="true" />
    </>
  );
}
