"use client";

import { evidenceUrl } from "@/lib/api";
import { useT, type MessageKey } from "@/lib/i18n";
import type { Profile } from "@/lib/types";
import type { EvidenceItem } from "./EvidenceTray";

const PROFILES: Profile[] = ["googlebot", "mobile_google", "desktop"];

const PROFILE_KEYS: Record<Profile, MessageKey> = {
  googlebot: "profile.googlebot",
  mobile_google: "profile.mobileGoogle",
  desktop: "profile.desktop",
};

/** Shows the latest screenshot for each visitor profile, side by side. */
export default function ThreeTruths({ shots }: { shots: EvidenceItem[] }) {
  const t = useT();
  return (
    <div className="grid grid-cols-1 gap-3.5 md:grid-cols-3">
      {PROFILES.map((p) => {
        const shot = [...shots].reverse().find((s) => s.profile === p);
        const label = t(PROFILE_KEYS[p]);
        return (
          <figure key={p} className="kv-card flex min-w-0 flex-col gap-3 p-3">
            <figcaption className="kv-label">{label}</figcaption>
            {shot ? (
              <div className="kv-tile">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={evidenceUrl(shot.path)} alt={t("threeTruths.alt", { label })} className="w-full" />
              </div>
            ) : (
              <div className="kv-inset flex aspect-video items-center justify-center p-3 text-center text-[13px] text-mute">
                {t("threeTruths.none")}
              </div>
            )}
          </figure>
        );
      })}
    </div>
  );
}
