export default function ReportPanel({ text }: { text: string }) {
  return (
    <div className="kv-card flex flex-col gap-3">
      <h2 className="kv-label">Report</h2>
      <div className="kv-inset min-h-24 whitespace-pre-wrap p-4 text-sm leading-relaxed text-ink">
        {text || <span className="text-mute">The report will stream in here.</span>}
      </div>
    </div>
  );
}
