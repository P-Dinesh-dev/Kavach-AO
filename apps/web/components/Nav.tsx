"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { logout, useAuthSnapshot } from "@/lib/auth";

const LINKS = [
  { href: "/", label: "Hunt", protected: true },
  { href: "/scan", label: "Scan", protected: true },
  { href: "/theatre", label: "Theatre", protected: true },
  { href: "/evidence", label: "Evidence", protected: true },
  { href: "/usage", label: "Usage", protected: true },
  { href: "/memory", label: "Memory", protected: true },
  { href: "/watchlist", label: "Watchlist", protected: true },
  { href: "/campaigns", label: "Campaigns", protected: true },
  { href: "/twins", label: "Lookalikes", protected: true },
  { href: "/check", label: "Check a link", protected: false },
  { href: "/guide", label: "Cleanup guide", protected: false },
  { href: "/health", label: "India health", protected: false },
];

export default function Nav() {
  const router = useRouter();
  const snap = useAuthSnapshot();
  // Protected links stay visible until the auth status is known, then hide when a login is required.
  const hideProtected = snap.ready && snap.required && !snap.loggedIn;
  const links = LINKS.filter((l) => !(hideProtected && l.protected));

  function onLogout() {
    logout();
    router.replace("/login");
  }

  return (
    <header className="border-b border-slate-200 bg-white">
      <nav className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
        <span className="font-semibold">Kavach</span>
        {links.map((l) => (
          <Link key={l.href} href={l.href} className="text-sm text-slate-700 hover:underline">
            {l.label}
          </Link>
        ))}
        {snap.loggedIn && (
          <button
            type="button"
            onClick={onLogout}
            className="ml-auto rounded border border-slate-300 px-3 py-1 text-sm text-slate-700 hover:bg-slate-50"
          >
            Log out
          </button>
        )}
      </nav>
    </header>
  );
}
