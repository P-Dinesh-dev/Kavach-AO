import type { ConnectionStatus } from "@/lib/api";
import { API } from "@/lib/api";
import { Notice, Pulse } from "@/components/ui";

export default function ApiBanner({ status }: { status: ConnectionStatus }) {
  if (status === "open") return null;
  if (status === "finished") {
    return <p className="kv-chip">Scan finished. Showing the full recording.</p>;
  }
  if (status === "closed") {
    return (
      <Notice>
        API offline ({API}). Retrying the live connection every few seconds. The page still works.
      </Notice>
    );
  }
  return (
    <p className="kv-chip">
      <Pulse />
      Connecting to live feed...
    </p>
  );
}
