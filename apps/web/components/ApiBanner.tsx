import type { ConnectionStatus } from "@/lib/api";
import { API } from "@/lib/api";

export default function ApiBanner({ status }: { status: ConnectionStatus }) {
  if (status === "open") return null;
  if (status === "finished") {
    return <p className="text-sm text-slate-500">Scan finished. Showing the full recording.</p>;
  }
  if (status === "closed") {
    return (
      <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        API offline ({API}). Retrying the live connection every few seconds. The page still works.
      </div>
    );
  }
  return <p className="text-sm text-slate-500">Connecting to live feed...</p>;
}
