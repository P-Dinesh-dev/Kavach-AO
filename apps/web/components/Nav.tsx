import Link from "next/link";

const LINKS = [
  { href: "/", label: "Hunt" },
  { href: "/scan", label: "Scan" },
  { href: "/theatre", label: "Theatre" },
  { href: "/evidence", label: "Evidence" },
  { href: "/watchlist", label: "Watchlist" },
  { href: "/check", label: "Check a link" },
  { href: "/health", label: "India health" },
];

export default function Nav() {
  return (
    <header className="border-b border-slate-200 bg-white">
      <nav className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
        <span className="font-semibold">Kavach</span>
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} className="text-sm text-slate-700 hover:underline">
            {l.label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
