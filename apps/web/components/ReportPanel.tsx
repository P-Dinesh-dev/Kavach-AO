export default function ReportPanel({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Report</h2>
      <div className="min-h-24 whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 text-sm leading-relaxed">
        {text || <span className="text-slate-400">The report will stream in here.</span>}
      </div>
    </div>
  );
}
