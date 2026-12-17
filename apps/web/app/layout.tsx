import type { Metadata } from "next";
import { cookies } from "next/headers";
import type { ReactNode } from "react";
import AuthGate from "@/components/AuthGate";
import Nav, { Rail } from "@/components/Nav";
import NavV1 from "@/components/v1/Nav";
import { UI_COOKIE, parseUi } from "@/lib/uiVersion";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kavach dashboard",
  description: "Detects hacked Indian official websites",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const ui = parseUi((await cookies()).get(UI_COOKIE)?.value);

  if (ui === "1") {
    // The original dashboard, exactly as it was before the redesign (pages live in app/v1).
    return (
      <html lang="en" className="ui-v1 h-full">
        <body className="flex min-h-full flex-col bg-slate-50 text-slate-900">
          <NavV1 />
          <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 p-4">
            <AuthGate>{children}</AuthGate>
          </main>
        </body>
      </html>
    );
  }

  return (
    <html lang="en" className="h-full">
      <body className="min-h-full bg-paper text-ink">
        <div className="flex min-h-screen">
          <Rail />
          <div className="flex min-w-0 flex-1 flex-col">
            <Nav />
            <main className="mx-auto w-full max-w-[1440px] flex-1 space-y-6 px-4 py-5 md:px-6 md:py-6">
              <AuthGate>{children}</AuthGate>
            </main>
          </div>
        </div>
      </body>
    </html>
  );
}
