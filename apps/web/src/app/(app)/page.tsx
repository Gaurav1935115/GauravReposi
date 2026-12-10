const KPIS = [
  "Marketing spend", "Net revenue", "MER", "Blended ROAS", "CAC", "New-customer CAC",
  "Conversion rate", "AOV", "Repeat purchase rate", "Contribution margin",
];

export default function ExecutiveDashboard() {
  return (
    <section>
      <h1 className="mb-1 text-2xl font-semibold">Executive Dashboard</h1>
      <p className="mb-6 text-sm text-slate-500">
        No data sources are connected yet. Figures appear here only once a live integration is syncing; nothing is estimated
        or mocked without a label.
      </p>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
        {KPIS.map((k) => (
          <div key={k} className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">{k}</div>
            <div className="mt-2 text-xl font-semibold text-slate-300">—</div>
            <span className="mt-2 inline-block rounded bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase text-slate-500">
              unavailable
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}
