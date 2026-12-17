import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { UI_COOKIE } from "./lib/uiVersion";

/**
 * Serves the original dashboard (app/v1) when the "kavach-ui" cookie says "1". The URLs stay the
 * same (/evidence, /scan/<id>, ...), so links inside either design work unchanged.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const wantsV1 = request.cookies.get(UI_COOKIE)?.value === "1";
  if (wantsV1 && !pathname.startsWith("/v1")) {
    return NextResponse.rewrite(new URL(`/v1${pathname === "/" ? "" : pathname}${search}`, request.url));
  }
  // Someone opening /v1/... directly with the new design selected gets the new page instead.
  if (!wantsV1 && (pathname === "/v1" || pathname.startsWith("/v1/"))) {
    return NextResponse.redirect(new URL(`${pathname.slice(3) || "/"}${search}`, request.url));
  }
  return NextResponse.next();
}

export const config = {
  // Pages only: not Next internals, static files or files with an extension (fonts, geojson, icons).
  matcher: ["/((?!_next/|favicon.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};
