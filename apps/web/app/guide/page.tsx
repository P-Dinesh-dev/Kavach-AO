"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { PageHead, Section } from "@/components/ui";
import { useT, type MessageKey, type TFunction } from "@/lib/i18n";

// Public page. No data and no API calls, so it works logged out. Plain language for IT staff.

function Term({ word, children }: { word: string; children: ReactNode }) {
  return (
    <li className="text-[13px] leading-relaxed">
      <span className="font-semibold">{word}</span>: {children}
    </li>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <p className="kv-mid text-ink/20" aria-hidden="true">
        {String(n).padStart(2, "0")}
      </p>
      <div className="space-y-2.5">
        <h3 className="kv-h3">{title}</h3>
        <div className="space-y-2.5 text-[13px] leading-relaxed text-mute">{children}</div>
      </div>
    </section>
  );
}

const GLOSSARY: readonly { word: MessageKey; key: MessageKey }[] = [
  { word: "guide.wBackup", key: "guide.gBackup" },
  { word: "guide.wCloaking", key: "guide.gCloaking" },
  { word: "guide.wRedirect", key: "guide.gRedirect" },
  { word: "guide.wConsole", key: "guide.gConsole" },
  { word: "guide.wSitemap", key: "guide.gSitemap" },
  { word: "guide.wNotFound", key: "guide.gNotFound" },
];

function stepsOf(t: TFunction): ReactNode[] {
  return [
    <Step key="1" n={1} title={t("guide.s1Title")}>
      <p>{t("guide.s1a")}</p>
      <p>{t("guide.s1b")}</p>
    </Step>,

    <Step key="2" n={2} title={t("guide.s2Title")}>
      <ul className="list-disc space-y-2 pl-5">
        <li>
          {t("guide.s2a")}
          <pre className="kv-term mt-2 max-w-full overflow-x-auto">site:yourdomain.gov.in</pre>
          {t("guide.s2aLook")}
        </li>
        <li>{t("guide.s2b")}</li>
        <li>{t("guide.s2c")}</li>
      </ul>
    </Step>,

    <Step key="3" n={3} title={t("guide.s3Title")}>
      <p>{t("guide.s3a")}</p>
      <ul className="list-disc space-y-2 pl-5">
        <li>
          <span className="font-semibold">.htaccess</span>: {t("guide.s3htaccess")}
        </li>
        <li>
          <span className="font-semibold">index.php</span> {t("guide.s3index")}
        </li>
        <li>
          <span className="font-semibold">wp-config.php</span>: {t("guide.s3wp")}
        </li>
        <li>
          <span className="font-semibold">{t("guide.s3unknownPhp")}</span> {t("guide.s3uploads")}
        </li>
        <li>
          <span className="font-semibold">{t("guide.s3cron")}</span>
          {t("guide.s3cronRest")}
        </li>
      </ul>
      <p>{t("guide.s3note")}</p>
    </Step>,

    <Step key="4" n={4} title={t("guide.s4Title")}>
      <p>
        <span className="font-semibold">{t("guide.s4term")}</span> {t("guide.s4rest")}
      </p>
    </Step>,

    <Step key="5" n={5} title={t("guide.s5Title")}>
      <p>
        <span className="font-semibold">{t("guide.s5cms")}</span> {t("guide.s5cmsRest")}
      </p>
      <p>
        <span className="font-semibold">{t("guide.s5plugin")}</span> {t("guide.s5pluginRest")} {t("guide.s5rest")}
      </p>
    </Step>,

    <Step key="6" n={6} title={t("guide.s6Title")}>
      <p>{t("guide.s6a")}</p>
      <ul className="list-disc space-y-2 pl-5">
        <li>{t("guide.s6b1")}</li>
        <li>
          {t("guide.s6b2a")} <span className="font-semibold">{t("guide.s6b2term")}</span> {t("guide.s6b2b")}
        </li>
        <li>{t("guide.s6b3")}</li>
      </ul>
      <p>{t("guide.s6c")}</p>
    </Step>,

    <Step key="7" n={7} title={t("guide.s7Title")}>
      <p>{t("guide.s7a")}</p>
    </Step>,

    <Step key="8" n={8} title={t("guide.s8Title")}>
      <p>
        {t("guide.s8a1")} <span className="font-semibold">{t("guide.s8term")}</span> {t("guide.s8a2")}
      </p>
      <p>{t("guide.s8b")}</p>
    </Step>,

    <Step key="9" n={9} title={t("guide.s9Title")}>
      <p>{t("guide.s9a")}</p>
      <p>
        {t("guide.s9b1")}{" "}
        <Link href="/check" className="kv-link">
          {t("nav.check")}
        </Link>{" "}
        {t("guide.s9b2")}
      </p>
    </Step>,

    <Step key="10" n={10} title={t("guide.s10Title")}>
      <p>
        {t("guide.s10a1")}{" "}
        <a href="mailto:incident@cert-in.org.in" className="kv-link break-all">
          incident@cert-in.org.in
        </a>
        {t("guide.s10a2")}
      </p>
      <p>{t("guide.s10b")}</p>
    </Step>,
  ];
}

export default function GuidePage() {
  const t = useT();
  return (
    <div className="space-y-8">
      <PageHead eyebrow={t("guide.eyebrow")} title={t("guide.title")} lede={t("guide.lede")} />

      <Section label={t("guide.signsLabel")} title={t("guide.signsTitle")}>
        <div className="kv-card-ink space-y-4">
          <ul className="space-y-4 text-[13px] leading-relaxed">
            <li>
              <span className="kv-h3 mr-1 text-signal">{t("guide.cloakingTitle")}</span>
              {t("guide.cloakingBody")}
            </li>
            <li>
              <span className="kv-h3 mr-1 text-signal">{t("guide.redirectTitle")}</span>
              {t("guide.redirectBody")}
            </li>
            <li>
              <span className="kv-h3 mr-1 text-signal">{t("guide.plantedTitle")}</span>
              {t("guide.plantedBody")}
            </li>
          </ul>
          <p className="border-t border-line-ink pt-4 text-[13px] text-mute-ink">{t("guide.doNotOpen")}</p>
        </div>
      </Section>

      <Section label={t("guide.stepsLabel")} title={t("guide.stepsTitle")}>
        <div className="grid gap-3.5 md:grid-cols-2">{stepsOf(t)}</div>
      </Section>

      <Section label={t("guide.glossaryLabel")} title={t("guide.glossaryTitle")}>
        <div className="kv-card md:p-6">
          <ul className="grid gap-x-8 gap-y-3 md:grid-cols-2">
            {GLOSSARY.map((g) => (
              <Term key={g.word} word={t(g.word)}>
                {t(g.key)}
              </Term>
            ))}
          </ul>
        </div>
      </Section>
    </div>
  );
}
