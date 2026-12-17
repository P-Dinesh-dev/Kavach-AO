import { evidenceUrl } from "@/lib/api";
import { PROFILE_LABELS } from "@/lib/format";
import type { Profile } from "@/lib/types";
import type { EvidenceItem } from "./EvidenceTray";

const PROFILES: Profile[] = ["googlebot", "mobile_google", "desktop"];

/** Shows the latest screenshot for each visitor profile, side by side. */
export default function ThreeTruths({ shots }: { shots: EvidenceItem[] }) {
  return (
    <div className="grid grid-cols-1 gap-3.5 md:grid-cols-3">
      {PROFILES.map((p) => {
        const shot = [...shots].reverse().find((s) => s.profile === p);
        return (
          <figure key={p} className="kv-card flex flex-col gap-3 p-3">
            <figcaption className="kv-label">{PROFILE_LABELS[p]}</figcaption>
            {shot ? (
              <div className="kv-tile">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={evidenceUrl(shot.path)} alt={`${PROFILE_LABELS[p]} view`} className="w-full" />
              </div>
            ) : (
              <div className="kv-inset flex aspect-video items-center justify-center p-3 text-center text-[13px] text-mute">
                No screenshot for this profile
              </div>
            )}
          </figure>
        );
      })}
    </div>
  );
}
