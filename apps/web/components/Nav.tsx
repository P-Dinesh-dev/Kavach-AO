"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { API } from "@/lib/api";
import { logout, useAuthSnapshot } from "@/lib/auth";
import { useT, type MessageKey, type TFunction } from "@/lib/i18n";
import { roleLabel, useSessionUser } from "@/lib/session";
import AgentCrew from "./AgentCrew";
import LanguageSwitch from "./LanguageSwitch";
import { replayTour } from "./Onboarding";

type Item = { href: string; labelKey: MessageKey; protected: boolean; adminOnly?: boolean; icon: ReactNode };

// 24px stroke icons, drawn with currentColor.
const I = {
  hunt: <><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2.5" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /></>,
  scan: <><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></>,
  theatre: <><rect x="3" y="4.5" width="18" height="12" rx="2" /><path d="M8 20h8M12 16.5V20" /><path d="m10.5 8.5 4 2-4 2z" /></>,
  evidence: <><path d="M4 6.5a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" /><path d="M9 13h6" /></>,
  usage: <><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>,
  memory: <><ellipse cx="12" cy="5.5" rx="7" ry="2.5" /><path d="M5 5.5v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-6" /><path d="M5 11.5v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-6" /></>,
  watch: <><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z" /><circle cx="12" cy="12" r="3" /></>,
  rootcause: <><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2M11 8v3l2 2" /></>,
  campaigns: <><circle cx="5" cy="6" r="2.2" /><circle cx="19" cy="6" r="2.2" /><circle cx="12" cy="18" r="2.2" /><path d="m6.8 7.4 4 8.8M17.2 7.4l-4 8.8M7.2 6h9.6" /></>,
  twins: <><rect x="3.5" y="3.5" width="11" height="11" rx="2" /><rect x="9.5" y="9.5" width="11" height="11" rx="2" /></>,
  check: <><path d="M12 3 4.5 6v5.5c0 4.6 3.2 8.2 7.5 9.5 4.3-1.3 7.5-4.9 7.5-9.5V6z" /><path d="m8.8 12 2.2 2.2 4.4-4.4" /></>,
  guide: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" /><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5" /></>,
  health: <><path d="M3 12h4l2.5-6 4 12 2.5-6H21" /></>,
  out: <><path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4" /><path d="M10 16l-4-4 4-4M6 12h10" /></>,
  tour: <><circle cx="12" cy="12" r="9" /><path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .9-1 1.6v.5" /><path d="M12 17h.01" /></>,
  chevron: <><path d="m6 9 6 6 6-6" /></>,
  admin: <><circle cx="9" cy="8" r="3.2" /><path d="M3 20c.7-3.2 3.1-5 6-5s5.3 1.8 6 5" /><path d="M16 5.5a3 3 0 0 1 0 5.8M18 15c1.6.6 2.6 2.2 3 5" /></>,
};

const LINKS: Item[] = [
  { href: "/", labelKey: "nav.hunt", protected: true, icon: I.hunt },
  { href: "/scan", labelKey: "nav.scan", protected: true, icon: I.scan },
  { href: "/theatre", labelKey: "nav.theatre", protected: true, icon: I.theatre },
  { href: "/evidence", labelKey: "nav.evidence", protected: true, icon: I.evidence },
  { href: "/rootcauses", labelKey: "nav.rootcauses", protected: true, icon: I.rootcause },
  { href: "/campaigns", labelKey: "nav.campaigns", protected: true, icon: I.campaigns },
  { href: "/twins", labelKey: "nav.twins", protected: true, icon: I.twins },
  { href: "/watchlist", labelKey: "nav.watchlist", protected: true, icon: I.watch },
  { href: "/memory", labelKey: "nav.memory", protected: true, icon: I.memory },
  { href: "/usage", labelKey: "nav.usage", protected: true, icon: I.usage },
  { href: "/admin", labelKey: "admin.navLabel", protected: true, adminOnly: true, icon: I.admin },
  { href: "/check", labelKey: "nav.check", protected: false, icon: I.check },
  { href: "/guide", labelKey: "nav.guide", protected: false, icon: I.guide },
  { href: "/health", labelKey: "nav.health", protected: false, icon: I.health },
];

function Icon({ children, size = 19 }: { children: ReactNode; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} className="flex-none" fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** Name of the current section for the breadcrumb ("/scan/abc/verdict" -> Scan / Verdict). */
function crumb(pathname: string, t: TFunction): string[] {
  const hit = LINKS.find((l) => l.href !== "/" && isActive(pathname, l.href));
  if (pathname.startsWith("/replay")) return [t("crumb.replay")];
  if (pathname === "/login") return [t("crumb.signin")];
  if (!hit) return pathname === "/" ? [t("nav.hunt")] : [];
  const parts = [t(hit.labelKey)];
  if (pathname.endsWith("/verdict")) parts.push(t("crumb.verdict"));
  else if (pathname !== hit.href) parts.push(t("crumb.detail"));
  return parts;
}

function useVisibleLinks() {
  const snap = useAuthSnapshot();
  const user = useSessionUser();
  // Protected links stay visible until the auth status is known, then hide when a login is required.
  const hideProtected = snap.ready && snap.required && !snap.loggedIn;
  // Admin links need the admin role. With auth off (local dev) the API treats every visitor as admin, so do we.
  const isAdmin = !snap.required || user?.role === "admin";
  const links = LINKS.filter((l) => !(hideProtected && l.protected) && !(l.adminOnly && !isAdmin));
  return { snap, user, links };
}

/** API reachability for the status pill: polled every 30 s. */
function useApiOnline(): boolean | null {
  const [online, setOnline] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const ping = () =>
      fetch(`${API}/api/health`, { cache: "no-store" })
        .then((r) => alive && setOnline(r.ok))
        .catch(() => alive && setOnline(false));
    ping();
    const id = setInterval(ping, 30_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);
  return online;
}

const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

/** Breadcrumb text that scrambles into place when it changes (reference ScrambleText on the crumb). */
function Scramble({ text }: { text: string }) {
  const [shown, setShown] = useState(text);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const id = requestAnimationFrame(() => setShown(text));
      return () => cancelAnimationFrame(id);
    }
    let frame = 0;
    const total = 14;
    const id = setInterval(() => {
      frame += 1;
      const fixed = Math.floor((frame / total) * text.length);
      setShown(
        text
          .split("")
          .map((c, i) => (i < fixed || c === " " ? c : GLYPHS[Math.floor(Math.random() * GLYPHS.length)]))
          .join(""),
      );
      if (frame >= total) {
        clearInterval(id);
        setShown(text);
      }
    }, 35);
    return () => clearInterval(id);
  }, [text]);
  return <>{shown}</>;
}

/** Centred search pill (reference): type a page name or a site, Enter jumps; "/" focuses it. */
function Search({ links }: { links: Item[] }) {
  const t = useT();
  const router = useRouter();
  const [q, setQ] = useState("");
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (e.key !== "/" || (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return;
      e.preventDefault();
      document.getElementById("kv-search")?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  function go(e: FormEvent) {
    e.preventDefault();
    const v = q.trim();
    if (!v) return;
    const hit = links.find((l) => t(l.labelKey).toLowerCase().startsWith(v.toLowerCase()));
    // A page name jumps to the page; anything else is treated as a site or link to check.
    router.push(hit ? hit.href : `/check?url=${encodeURIComponent(v)}`);
    setQ("");
  }
  return (
    <form
      onSubmit={go}
      role="search"
      className="absolute left-1/2 top-1/2 hidden h-[34px] w-[340px] -translate-x-1/2 -translate-y-1/2 items-center gap-2 rounded-full bg-ink/[0.06] pl-3.5 pr-2 text-mute transition-shadow focus-within:bg-paper focus-within:shadow-[0_0_0_1px_rgba(5,5,6,.12),0_0_0_4px_rgba(255,79,26,.22)] lg:flex"
    >
      <svg viewBox="0 0 24 24" className="h-[14px] w-[14px] flex-none" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="6.5" />
        <path d="m20 20-4.2-4.2" />
      </svg>
      <input
        id="kv-search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={t("nav.searchPlaceholder")}
        aria-label={t("nav.searchLabel")}
        className="h-full min-w-0 flex-1 border-0 bg-transparent font-mono text-[11px] tracking-[0.02em] text-ink outline-none placeholder:text-mute"
      />
      <kbd aria-hidden="true" className="grid h-[18px] min-w-[18px] place-items-center rounded-[5px] border border-line font-mono text-[10px] text-mute">/</kbd>
    </form>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <span className="relative grid h-7 w-7 place-items-center rounded-full bg-[conic-gradient(var(--color-signal),var(--color-gold),var(--color-signal))]">
        <span className="absolute inset-[2px] rounded-full bg-ink" />
        <span className="relative font-display text-[11px] text-paper [font-variation-settings:'wght'_850,'wdth'_100]">K</span>
      </span>
      <span className="font-display text-[16px] tracking-[-0.02em] [font-variation-settings:'wght'_780,'wdth'_112]">Kavach</span>
    </span>
  );
}

/** Left icon rail (md and up), at the reference's proportions: 88px wide under the top bar, 56px
 *  rounded-square items spread down the full height, one signal tile that slides to the active
 *  page (white icon, soft glow), icons that slide in on load, log out pinned to the bottom. */
export function Rail() {
  const t = useT();
  const pathname = usePathname();
  const router = useRouter();
  const { snap, links } = useVisibleLinks();
  if (pathname === "/login") return null;
  const active = links.findIndex((l) => isActive(pathname, l.href));
  // Item spacing: 66px like the reference, tighter on short screens so the log out button still fits.
  const step = `min(66px, calc((100vh - 56px - 110px) / ${Math.max(1, links.length)}))`;

  function onLogout() {
    logout();
    router.replace("/login");
  }

  return (
    <aside
      className="sticky top-14 hidden h-[calc(100vh-56px)] w-[88px] flex-none border-r border-line bg-paper-3/70 md:block"
      style={{ "--step": step } as CSSProperties}
    >
      <nav className="relative h-full" aria-label={t("nav.main")}>
        {active >= 0 && (
          <span
            aria-hidden="true"
            className="kv-rail-pill absolute left-4 top-[25px] h-14 w-14 rounded-2xl bg-signal shadow-[0_10px_28px_-8px_rgba(255,79,26,0.75)]"
            style={{ transform: `translateY(calc(var(--step) * ${active}))` }}
          />
        )}
        {links.map((l, i) => {
          const on = i === active;
          const label = t(l.labelKey);
          return (
            <Link
              key={l.href}
              href={l.href}
              aria-label={label}
              aria-current={on ? "page" : undefined}
              data-tip={label}
              style={{ top: `calc(25px + var(--step) * ${i})`, animationDelay: `${100 + i * 25}ms` }}
              className={`kv-ri absolute left-4 z-[1] grid h-14 w-14 place-items-center rounded-2xl transition-colors duration-200 ${
                on ? "text-paper" : "text-ink/65 hover:bg-ink/[0.06] hover:text-ink"
              }`}
            >
              <Icon size={26}>{l.icon}</Icon>
            </Link>
          );
        })}
        {snap.loggedIn && (
          <button
            type="button"
            onClick={onLogout}
            aria-label={t("nav.logout")}
            data-tip={t("nav.logout")}
            className="kv-ri absolute bottom-[25px] left-4 z-[1] grid h-14 w-14 place-items-center rounded-2xl text-ink/65 transition-colors hover:bg-ink/[0.06] hover:text-signal"
          >
            <Icon size={26}>{I.out}</Icon>
          </button>
        )}
      </nav>
    </aside>
  );
}

/** Top bar: wordmark, breadcrumb, language switch, tour, API status and log out. On phones the
 *  section links sit behind one "Menu" row (no sideways scrolling). */
export default function Nav() {
  const t = useT();
  const pathname = usePathname();
  const router = useRouter();
  const { snap, user, links } = useVisibleLinks();
  const online = useApiOnline();
  const [menuOpen, setMenuOpen] = useState(false);
  if (pathname === "/login") return null;
  const parts = crumb(pathname, t);
  const current = links.find((l) => isActive(pathname, l.href));

  function onLogout() {
    logout();
    router.replace("/login");
  }

  const apiLabel = online === null ? t("nav.apiChecking") : online ? t("nav.apiOnlineShort") : t("nav.apiOfflineShort");

  return (
    <header className="sticky top-0 z-20 border-b border-line bg-paper/90 backdrop-blur-md">
      <div className="kv-drop relative flex h-14 items-center gap-3 px-4 md:pl-0 md:pr-5">
        <Link href="/" className="flex min-w-0 items-center gap-2.5">
          <span className="md:hidden">
            <Wordmark />
          </span>
          {/* over the rail, as in the reference: the wordmark centred in an 88px cell */}
          <span className="hidden w-[88px] flex-none justify-center font-display text-[15px] uppercase tracking-[0.03em] [font-variation-settings:'wght'_820,'wdth'_92] md:flex">
            Kavach
          </span>
          <span className="kv-label hidden !text-[9.5px] md:inline">{t("nav.dashboard")}</span>
          {parts.map((p) => (
            <span key={p} className="kv-label hidden items-center gap-2.5 !text-[9.5px] !text-ink md:flex">
              <span className="text-ink/30" aria-hidden="true">/</span>
              <Scramble text={p} />
            </span>
          ))}
        </Link>
        <Search links={links} />
        <AgentCrew
          width={230}
          className="pointer-events-none absolute right-[130px] top-[3px] hidden text-ink 2xl:block"
        />
        <div className="ml-auto flex items-center gap-2">
          <LanguageSwitch />
          <button
            type="button"
            onClick={replayTour}
            aria-label={t("nav.tour")}
            title={t("nav.tour")}
            className="inline-flex h-8 flex-none items-center gap-1.5 rounded-full border border-line px-2 text-[12px] font-medium text-ink transition-colors hover:bg-ink/5 md:px-2.5"
          >
            <Icon size={16}>{I.tour}</Icon>
            <span className="hidden md:inline">{t("nav.tour")}</span>
          </button>
          <span
            className={`inline-flex h-7 flex-none items-center gap-1.5 rounded-full border px-1.5 text-[11px] font-medium md:pl-2 md:pr-2.5 ${
              online ? "border-signal/45 text-ink" : "border-line text-ink"
            }`}
            title={online === false ? t("nav.apiOffline", { api: API }) : t("nav.apiOnline")}
          >
            <i
              aria-hidden="true"
              className={`h-[7px] w-[7px] rounded-full ${
                online ? "bg-signal shadow-[0_0_0_3px_rgba(255,79,26,0.22)]" : "bg-ink/30"
              }`}
            />
            <span className="sr-only md:not-sr-only">{apiLabel}</span>
          </span>
          {snap.loggedIn && (
            <div className="flex min-w-0 items-center gap-1">
              {/* Username and role on tablets and up; phones keep only the sign-out button to avoid sideways overflow. */}
              {user && (
                <span className="hidden h-7 min-w-0 items-center gap-1.5 rounded-full bg-ink/[0.06] pl-2.5 pr-1 text-[11.5px] font-medium md:inline-flex">
                  <span className="max-w-[120px] truncate">{user.username}</span>
                  <span className={`kv-chip !h-[22px] !px-2 !text-[10.5px] ${user.role === "admin" ? "kv-chip-ink" : ""}`}>
                    {roleLabel(t, user.role)}
                  </span>
                </span>
              )}
              <button
                type="button"
                onClick={onLogout}
                title={t("admin.signOut")}
                aria-label={user ? `${t("admin.signOut")} (${user.username})` : t("admin.signOut")}
                className="grid h-7 w-7 flex-none place-items-center rounded-full text-ink/65 transition-colors hover:bg-ink/[0.06] hover:text-signal"
              >
                <Icon size={16}>{I.out}</Icon>
              </button>
            </div>
          )}
        </div>
      </div>
      <div className="border-t border-line px-4 py-2 md:hidden">
        <button
          type="button"
          aria-expanded={menuOpen}
          aria-controls="kv-mobile-nav"
          onClick={() => setMenuOpen((open) => !open)}
          className="flex min-h-11 w-full items-center justify-between gap-3 rounded-xl bg-ink/[0.06] px-3 text-left text-[13px] font-medium text-ink"
        >
          <span className="flex min-w-0 items-center gap-2">
            {current && <Icon>{current.icon}</Icon>}
            <span className="truncate">{current ? t(current.labelKey) : t("nav.menu")}</span>
          </span>
          <span className="flex flex-none items-center gap-2 text-mute">
            <span className="kv-label !text-[10px]">{t("nav.menu")}</span>
            <span className={`transition-transform ${menuOpen ? "rotate-180" : ""}`}>
              <Icon size={16}>{I.chevron}</Icon>
            </span>
          </span>
        </button>
        {menuOpen && (
          <nav id="kv-mobile-nav" aria-label={t("nav.main")} className="mt-2 grid grid-cols-2 gap-1.5 pb-1">
            {links.map((l) => {
              const on = isActive(pathname, l.href);
              return (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={on ? "page" : undefined}
                  onClick={() => setMenuOpen(false)}
                  className={`inline-flex min-h-11 items-center gap-2 rounded-xl px-3 text-[13px] font-medium ${
                    on ? "bg-signal text-ink" : "bg-ink/5 text-ink"
                  }`}
                >
                  <Icon>{l.icon}</Icon>
                  <span className="min-w-0 break-words">{t(l.labelKey)}</span>
                </Link>
              );
            })}
          </nav>
        )}
      </div>
    </header>
  );
}
