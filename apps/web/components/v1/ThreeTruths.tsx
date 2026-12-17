import { evidenceUrl } from "@/lib/api";
import { PROFILE_LABELS } from "@/lib/v1/format";
import type { Profile } from "@/lib/types";
import type { EvidenceItem } from "./EvidenceTray";

const PROFILES: Profile[] = ["googlebot", "mobile_google", "desktop"];

/** Shows the latest screenshot for each visitor profile, side by side. */
export default function ThreeTruths({ shots }: { shots: EvidenceItem[] }) {
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
      {PROFILES.map((p) => {
        const shot = [...shots].reverse().find((s) => s.profile === p);
        return (
          <figure key={p} className="flex flex-col gap-1 rounded border border-slate-200 bg-white p-2">
            <figcaption className="text-sm font-semibold">{PROFILE_LABELS[p]}</figcaption>
            {shot ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={evidenceUrl(shot.path)} alt={`${PROFILE_LABELS[p]} view`} className="w-full rounded" />
            ) : (
              <div className="flex aspect-video items-center justify-center rounded bg-slate-100 text-xs text-slate-400">
                No screenshot for this profile
              </div>
            )}
          </figure>
        );
      })}
    </div>
  );
}
