import type { Metadata } from "next";
import type { ReactNode } from "react";
import AuthGate from "@/components/AuthGate";
import Nav, { Rail } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kavach dashboard",
  description: "Detects hacked Indian official websites",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="h-full">
      <body className="min-h-full bg-paper text-ink">
        <div className="flex min-h-screen">
          <Rail />
          <div className="flex min-w-0 flex-1 flex-col">
            <Nav />
            <main className="mx-auto w-full max-w-[1320px] flex-1 space-y-8 px-4 py-6 md:px-8 md:py-10">
              <AuthGate>{children}</AuthGate>
            </main>
          </div>
        </div>
      </body>
    </html>
  );
}
