"use client";

import type { ConnectionStatus } from "@/lib/api";
import { API } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { Notice, Pulse } from "@/components/ui";

export default function ApiBanner({ status }: { status: ConnectionStatus }) {
  const t = useT();
  if (status === "open") return null;
  if (status === "finished") {
    return <p className="kv-chip">{t("apiBanner.finished")}</p>;
  }
  if (status === "closed") {
    return <Notice>{t("apiBanner.offline", { api: API })}</Notice>;
  }
  return (
    <p className="kv-chip">
      <Pulse />
      {t("apiBanner.connecting")}
    </p>
  );
}
