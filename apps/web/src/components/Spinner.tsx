/** Circular progress indicators for data that is loading. */

export function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <span aria-hidden className={`inline-block shrink-0 animate-spin rounded-full border-2 border-slate-300 border-t-blue-600 ${className}`} />
  );
}

/** First load: a centred circle in place of the tables. */
export function LoadingBlock({ label = "Loading data…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-3 rounded-lg border border-slate-200 bg-white py-12 text-sm text-slate-500">
      <Spinner className="h-6 w-6" />
      {label}
    </div>
  );
}

/** Reloading after a filter change: a small circle beside the controls while the old figures stay visible. */
export function Refreshing({ on, label = "Updating…" }: { on: boolean; label?: string }) {
  if (!on) return null;
  return (
    <span role="status" className="inline-flex items-center gap-1.5 text-xs text-slate-500">
      <Spinner className="h-3.5 w-3.5" />
      {label}
    </span>
  );
}
