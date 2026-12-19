import type { Metadata } from "next";
import { cookies } from "next/headers";
import type { ReactNode } from "react";
import AuthGate from "@/components/AuthGate";
import Stage from "@/components/Stage";
import Nav, { Rail } from "@/components/Nav";
import NavV1, { Rail as RailV1 } from "@/components/v1/Nav";
import Onboarding from "@/components/Onboarding";
import { I18nProvider } from "@/lib/i18n";
import { UI_COOKIE, parseUi } from "@/lib/uiVersion";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kavach dashboard",
  description: "Detects hacked Indian official websites",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const ui = parseUi((await cookies()).get(UI_COOKIE)?.value);

  if (ui === "1") {
    // UI 1: the first VIVAKTI-style design (commit 930c47c); its pages live in app/v1.
    return (
      <html lang="en" className="ui-v1 h-full">
        <body className="min-h-full bg-paper text-ink">
          <div className="flex min-h-screen">
            <RailV1 />
            <div className="flex min-w-0 flex-1 flex-col">
              <NavV1 />
              <main className="mx-auto w-full max-w-[1320px] flex-1 space-y-8 px-4 py-6 md:px-8 md:py-10">
                <AuthGate>{children}</AuthGate>
              </main>
            </div>
          </div>
        </body>
      </html>
    );
  }

  return (
    <html lang="en" className="h-full">
      <body className="min-h-full bg-paper text-ink">
        <I18nProvider>
          {/* reference layout: the top bar spans the full width (wordmark over the rail), rail + screen below */}
          <Nav />
          <div className="flex min-h-[calc(100vh-56px)]">
            <Rail />
            <main className="mx-auto w-full min-w-0 max-w-[1440px] flex-1 space-y-6 px-4 py-5 md:px-6 md:py-6">
              <AuthGate>
                <Stage>{children}</Stage>
              </AuthGate>
            </main>
          </div>
          <Onboarding />
        </I18nProvider>
      </body>
    </html>
  );
}
