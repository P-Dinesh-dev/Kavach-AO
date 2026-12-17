// Which dashboard design to show: "2" (the VIVAKTI-style redesign, default) or "1" (the original).
// Stored in a cookie so the server can pick the layout and proxy.ts can route pages to app/v1.
export const UI_COOKIE = "kavach-ui";
export type UiVersion = "1" | "2";

export function parseUi(value: string | undefined): UiVersion {
  return value === "1" ? "1" : "2";
}
