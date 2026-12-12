"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import {
  formatKeywords, parseKeywords, progressText, relativeTime, STATUS_STYLE, type CatalogItem, type Connection, type Run,
} from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { LoadingBlock } from "@/components/Spinner";

const BUSY = "A sync is running. Wait for it to finish.";

function Badge({ value }: { value: string }) {
  return <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[value] ?? ""}`}>{value}</span>;
}

async function loadAll(brandId: string | undefined) {
  const qs = brandId ? `?brand_id=${brandId}` : "";
  const [connections, catalog] = await Promise.all([
    api<Connection[]>(`/api/v1/integrations${qs}`),
    api<CatalogItem[]>("/api/v1/integrations/catalog"),
  ]);
  return { connections, catalog };
}

export default function IntegrationsPage() {
  const { me, brand } = useSession();
  const [connections, setConnections] = useState<Connection[]>([]);
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [runs, setRuns] = useState<Record<string, Run[]>>({});
  const [message, setMessage] = useState<string | null>(null);
  // Which add-form last submitted, so its result shows under that form only (null = page-level message).
  const [formFor, setFormFor] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  // Connections whose sync was just queued: buttons stay disabled until the worker picks it up (or 2 minutes pass).
  const [queuedAt, setQueuedAt] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    loadAll(brand?.id).then(
      (d) => {
        if (cancelled) return;
        setLoaded(true);
        setConnections(d.connections);
        // Forget a queued marker once its run shows as running, or after 2 minutes.
        setQueuedAt((prev) => {
          const now = Date.now();
          const next = Object.fromEntries(Object.entries(prev).filter(
            ([id, at]) => now - at < 120_000 && !d.connections.find((c) => c.id === id)?.running,
          ));
          return Object.keys(next).length === Object.keys(prev).length ? prev : next;
        });
        setCatalog(d.catalog);
      },
      (e: unknown) => {
        if (cancelled) return;
        setLoaded(true);
        setMessage(e instanceof ApiError ? e.message : "Could not load integrations");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [me, brand, reloadKey]);

  // Syncs run in the background, so refresh the page data while it's visible: every 5 s while a sync is
  // running or queued (to move the progress bar), otherwise every 30 s.
  const active = connections.some((c) => c.running) || Object.keys(queuedAt).length > 0;
  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState === "visible") setReloadKey((k) => k + 1);
    }, active ? 5_000 : 30_000);
    return () => clearInterval(t);
  }, [active]);

  // Keep any open sync-history tables in step with the connection cards (they were fetched once and went stale).
  const openRunIds = Object.keys(runs).sort().join(",");
  useEffect(() => {
    if (!openRunIds) return;
    let cancelled = false;
    Promise.all(
      openRunIds.split(",").map((id) => api<Run[]>(`/api/v1/integrations/${id}/runs`).then((r) => [id, r] as const)),
    ).then(
      (pairs) => !cancelled && setRuns((prev) => ({ ...prev, ...Object.fromEntries(pairs.filter(([id]) => id in prev)) })),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refetch on reload only, not when the set changes
  }, [reloadKey]);

  const brandName = (id: string) => me?.brands.find((b) => b.id === id)?.name ?? "";
  const canManage = (id: string) => me?.brands.find((b) => b.id === id)?.permissions.includes("integrations.manage");

  const manageable = (me?.brands ?? []).filter((b) => b.permissions.includes("integrations.manage"));

  const act = async (fn: () => Promise<unknown>, ok: string, form: string | null = null): Promise<boolean> => {
    setMessage(null);
    setFormFor(form);
    try {
      await fn();
      setMessage(ok);
      setReloadKey((k) => k + 1);
      return true;
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : "Something went wrong");
      return false;
    }
  };

  // Google sends the person back to /integrations/google/callback, which finishes (or renews) the connection.
  const connectWithGoogle = (brandId: string, property: string, name: string, form: string | null = null) =>
    act(async () => {
      const r = await api<{ url: string }>("/api/v1/integrations/google/start", { method: "POST", body: JSON.stringify({
        brand_id: brandId, property, display_name: name || "Search Console",
        redirect_uri: `${window.location.origin}/integrations/google/callback`,
      }) });
      window.location.assign(r.url);
    }, "Opening Google sign-in…", form);

  const busy = (c: Connection) => Boolean(c.running || queuedAt[c.id]);
  const markQueued = (id: string) => setQueuedAt((prev) => ({ ...prev, [id]: Date.now() }));

  const toggleRuns = async (id: string) => {
    if (runs[id]) {
      setRuns((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== id)));
      return;
    }
    const r = await api<Run[]>(`/api/v1/integrations/${id}/runs`);
    setRuns((prev) => ({ ...prev, [id]: r }));
  };

  if (!me) return null;
  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Integrations</h1>
        <p className="text-sm text-slate-500">
          Live = synced within its schedule. Cached = last good data is older than that. Unavailable = never synced.
        </p>
      </div>
      {message && <p role="status" className="text-sm text-slate-700">{message}</p>}

      {!loaded && <LoadingBlock label="Loading connections…" />}
      {loaded && connections.length === 0 && (
        <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">
          No data sources are connected yet.
        </p>
      )}

      <div className="space-y-4">
        {connections.map((c) => (
          <div key={c.id} className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-medium">{c.display_name || c.integration_key}</h2>
              <span className="text-sm text-slate-500">
                {c.external_account_id} · {brandName(c.brand_id)}{c.google_account ? ` · via ${c.google_account}` : ""}
              </span>
              <Badge value={c.status} />
              <Badge value={c.data_status} />
              <span className="ml-auto text-xs text-slate-500">Level {c.automation_level} · every {c.sync_frequency_minutes} min</span>
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm md:grid-cols-4">
              <dt className="text-slate-500">Last success</dt><dd>{relativeTime(c.last_success_at)}</dd>
              <dt className="text-slate-500">History imported to</dt>
              <dd>{c.backfill_completed_at ? "complete" : c.backfill_until ? c.backfill_until.slice(0, 10) : "not started"}</dd>
              <dt className="text-slate-500">API calls (30 days)</dt><dd>{(c.usage_30d.calls ?? 0).toLocaleString()}</dd>
              {c.integration_key === "dataforseo" ? (
                <>
                  <dt className="text-slate-500">Spend (30 days)</dt>
                  <dd>US${(c.usage_30d.usd ?? 0).toFixed(2)} of US${c.monthly_budget_usd ?? "50"} a month</dd>
                </>
              ) : (
                <>
                  <dt className="text-slate-500">Cost points (30 days)</dt><dd>{(c.usage_30d.points ?? 0).toLocaleString()}</dd>
                </>
              )}
            </dl>
            {c.integration_key === "dataforseo" && (
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-slate-600">Tracked keywords ({c.keywords?.length ?? 0})</summary>
                {canManage(c.brand_id) ? (
                  <form className="mt-2 space-y-2" onSubmit={(e) => {
                    e.preventDefault();
                    setFormFor(null);
                    const f = new FormData(e.currentTarget);
                    const { keywords, errors } = parseKeywords(String(f.get("keywords") ?? ""));
                    if (errors.length) { setMessage(errors.join(" ")); return; }
                    const budget = String(f.get("budget") ?? "").trim();
                    void act(() => api(`/api/v1/integrations/${c.id}/keywords`, { method: "PUT", body: JSON.stringify({
                      keywords, monthly_budget_usd: budget ? Number(budget) : null,
                    }) }), "Keywords saved. They are checked once a day.");
                  }}>
                    <textarea name="keywords" rows={6} defaultValue={formatKeywords(c.keywords)}
                      className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs" />
                    <label className="flex items-center gap-2 text-xs text-slate-600">
                      Monthly budget (US$)
                      <input name="budget" type="number" min={1} max={1000} defaultValue={c.monthly_budget_usd ?? ""}
                        className="w-24 rounded border border-slate-300 px-2 py-1" />
                    </label>
                    <button type="submit" className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100">Save keywords</button>
                  </form>
                ) : (
                  <pre className="mt-2 whitespace-pre-wrap text-xs text-slate-600">{formatKeywords(c.keywords)}</pre>
                )}
              </details>
            )}
            {c.last_error_message && (
              <p className="mt-2 rounded bg-red-50 px-2 py-1 text-sm text-red-700">
                {relativeTime(c.last_error_at)}: {c.last_error_message}
              </p>
            )}
            {c.quality.length > 0 && (
              <p className="mt-2 text-xs text-slate-600">
                Data quality: {c.quality.map((q) => `${q.check} ${q.status} (${q.observed})`).join(" · ")}
              </p>
            )}
            {(c.running || queuedAt[c.id]) && (() => {
              const p = c.running ? progressText(c.running, c.integration_key) : { label: "Waiting to start", percent: null };
              return (
                <div className="mt-3 rounded bg-blue-50 px-3 py-2 text-sm text-blue-900" role="status" aria-live="polite">
                  <div className="flex flex-wrap justify-between gap-2">
                    <span>{c.running ? `Sync running (${c.running.kind}): ${p.label}` : "Sync queued: waiting to start"}</span>
                    {c.running && <span className="text-xs text-blue-700">started {relativeTime(c.running.started_at)}</span>}
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded bg-blue-100">
                    {p.percent == null ? (
                      <div className="h-full w-1/3 animate-pulse rounded bg-blue-400" />
                    ) : (
                      <div className="h-full rounded bg-blue-600 transition-all" style={{ width: `${p.percent}%` }} />
                    )}
                  </div>
                </div>
              );
            })()}
            <div className="mt-3 flex flex-wrap gap-2 text-sm">
              {canManage(c.brand_id) && (
                <>
                  <button type="button" className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100"
                    onClick={() => void act(() => api(`/api/v1/integrations/${c.id}/test`, { method: "POST" }), "Connection tested")}>
                    Test connection
                  </button>
                  {c.integration_key === "search_console" && (
                    <button type="button"
                      className={c.status === "error"
                        ? "rounded bg-slate-900 px-2 py-1 text-white"
                        : "rounded border border-slate-300 px-2 py-1 hover:bg-slate-100"}
                      title="Sign in again, for example after access was revoked or to switch Google account"
                      onClick={() => void connectWithGoogle(c.brand_id, c.external_account_id, c.display_name)}>
                      {c.google_account ? "Reconnect Google" : "Switch to Google sign-in"}
                    </button>
                  )}
                  <button type="button" disabled={busy(c)} title={busy(c) ? BUSY : undefined}
                    className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
                    onClick={() => void act(() => api(`/api/v1/integrations/${c.id}/refresh`, { method: "POST" }), "Refresh started. Progress shows on the card.").then((ok) => ok && markQueued(c.id))}>
                    Refresh now
                  </button>
                  <form className="flex gap-1" onSubmit={(e) => {
                    e.preventDefault();
                    const start = new FormData(e.currentTarget).get("start");
                    void act(() => api(`/api/v1/integrations/${c.id}/backfill`, {
                      method: "POST", body: JSON.stringify({ start_date: start }),
                    }), "History import started. Progress shows on the card.").then((ok) => ok && markQueued(c.id));
                  }}>
                    <input name="start" type="date" required className="rounded border border-slate-300 px-1" aria-label="Import history from" />
                    <button type="submit" disabled={busy(c)} title={busy(c) ? BUSY : undefined}
                      className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50">Import history</button>
                  </form>
                </>
              )}
              <button type="button" className="rounded px-2 py-1 text-slate-600 hover:bg-slate-100" onClick={() => void toggleRuns(c.id)}>
                {runs[c.id] ? "Hide" : "Show"} sync history
              </button>
            </div>
            {runs[c.id] && (
              <table className="mt-3 w-full text-left text-xs">
                <thead><tr className="text-slate-500"><th>Started</th><th>Kind</th><th>Status</th><th>Rows in</th><th>Valid</th><th>Rejected</th><th>Error</th></tr></thead>
                <tbody>
                  {runs[c.id].map((r) => (
                    <tr key={r.id} className="border-t border-slate-100">
                      <td>{relativeTime(r.started_at)}</td><td>{r.kind}</td><td>{r.status === "running" ? (
                        <><Badge value="running" />{r.progress_total ? ` ${r.progress_done ?? 0} of ${r.progress_total}` : ""}</>
                      ) : (
                        <><Badge value={r.status === "succeeded" ? "connected" : r.status === "failed" ? "error" : "degraded"} /> {r.status}</>
                      )}</td>
                      <td>{r.rows_in}</td><td>{r.rows_valid}</td><td>{r.rows_rejected}</td>
                      <td className="max-w-md truncate" title={[r.error, ...r.sample_errors].filter(Boolean).join("\n")}>{r.error ?? r.sample_errors[0] ?? ""}</td>
                    </tr>
                  ))}
                  {runs[c.id].length === 0 && <tr><td colSpan={7} className="py-2 text-slate-500">No syncs yet.</td></tr>}
                </tbody>
              </table>
            )}
          </div>
        ))}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-medium">Available and planned integrations</h2>
        <ul className="grid grid-cols-1 gap-1 text-sm md:grid-cols-2">
          {catalog.map((i) => (
            <li key={i.key} className="flex justify-between border-b border-slate-100 py-1">
              <span>{i.name}</span>
              <span className="text-xs text-slate-500">{i.available ? "available" : `planned · Phase ${i.phase}`}</span>
            </li>
          ))}
        </ul>
      </div>

      {manageable.length > 0 && (
        <form className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-sm" onSubmit={(e) => {
          e.preventDefault();
          setFormFor("shopify");
          const f = new FormData(e.currentTarget);
          const form = e.currentTarget;
          const target = String(f.get("brand_id"));
          // The list shows only the brand picked in the header, so say where a new connection went.
          const hidden = brand && brand.id !== target ? ` Switch the brand at the top to ${brandName(target)} to see it.` : "";
          void act(() => api("/api/v1/integrations", { method: "POST", body: JSON.stringify({
            brand_id: f.get("brand_id"), integration_key: "shopify", external_account_id: f.get("shop"),
            display_name: f.get("name"), secret_ref: f.get("secret_ref"),
            client_id: String(f.get("client_id") ?? "").trim() || null,
            webhook_secret_ref: f.get("webhook_secret_ref") || null,
          }) }), `Connection added to ${brandName(target)}. Use Test connection next.${hidden}`, "shopify").then((ok) => {
            // Keep what was typed when the request fails, so it can be corrected.
            if (ok) form.reset();
          });
        }}>
          <h2 className="font-medium">Connect a Shopify store</h2>
          <p className="text-xs text-slate-500">
            For a Dev Dashboard app, enter its client ID and store its client secret in Google Secret Manager;
            the platform exchanges them for a 24-hour token and refreshes it. For a legacy custom app, leave the
            client ID empty and store its Admin API token instead. Either way, paste only the Secret Manager
            reference (gsm:projects/…/secrets/…/versions/latest): secrets are never typed into or stored by this app.
          </p>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            <select name="brand_id" required defaultValue={brand?.id ?? manageable[0]?.id} className="rounded border border-slate-300 px-2 py-1">
              {manageable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
            <input name="shop" required placeholder="store.myshopify.com" className="rounded border border-slate-300 px-2 py-1" />
            <input name="name" placeholder="Display name" className="rounded border border-slate-300 px-2 py-1" />
            <input name="client_id" placeholder="App client ID (Dev Dashboard apps)" className="rounded border border-slate-300 px-2 py-1" />
            <input name="secret_ref" required placeholder="gsm:projects/…/secrets/…/versions/latest" className="rounded border border-slate-300 px-2 py-1" />
            <input name="webhook_secret_ref" placeholder="Webhook secret reference (optional)" className="rounded border border-slate-300 px-2 py-1" />
          </div>
          <button type="submit" className="rounded bg-slate-900 px-3 py-1 text-white">Add connection</button>
          {/* The page-level message is far above this form, so repeat it here where the person is looking. */}
          {message && formFor === "shopify" && <p className="text-sm text-slate-700">{message}</p>}
        </form>
      )}

      {manageable.length > 0 && (
        <form className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-sm" onSubmit={(e) => {
          e.preventDefault();
          setFormFor("search_console");
          const f = new FormData(e.currentTarget);
          const form = e.currentTarget;
          const target = String(f.get("brand_id"));
          const via = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
          if (via === "google") {
            // Google sends the person back to /integrations/google/callback, which finishes the connection.
            void connectWithGoogle(target, String(f.get("property") ?? "").trim(), String(f.get("name") ?? ""), "search_console");
            return;
          }
          const hidden = brand && brand.id !== target ? ` Switch the brand at the top to ${brandName(target)} to see it.` : "";
          void act(() => api("/api/v1/integrations", { method: "POST", body: JSON.stringify({
            brand_id: f.get("brand_id"), integration_key: "search_console",
            external_account_id: String(f.get("property") ?? "").trim(), display_name: f.get("name"),
          }) }), `Search Console property added to ${brandName(target)}. Use Test connection next.${hidden}`, "search_console").then((ok) => {
            if (ok) form.reset();
          });
        }}>
          <h2 className="font-medium">Connect a Search Console property</h2>
          <p className="text-xs text-slate-500">
            Sign in with a Google account that is an owner or user of the property and allow read-only Search Console
            access. Use a shared marketing account if you can, so the connection doesn&apos;t depend on one person; access
            can be revoked any time in that Google account&apos;s settings. The first sync loads the last 16 months; after
            that it refreshes twice a day.
          </p>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            <select name="brand_id" required defaultValue={brand?.id ?? manageable[0]?.id} className="rounded border border-slate-300 px-2 py-1">
              {manageable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
            <input name="property" required placeholder="sc-domain:example.com or https://www.example.com/" className="rounded border border-slate-300 px-2 py-1" />
            <input name="name" placeholder="Display name" className="rounded border border-slate-300 px-2 py-1" />
          </div>
          <button type="submit" value="google" className="rounded bg-slate-900 px-3 py-1 text-white">Connect with Google</button>
          <details className="text-xs text-slate-500">
            <summary className="cursor-pointer">Other ways to connect</summary>
            <p className="mt-1">
              If Google accepts it, add the platform&apos;s service account (mos-runtime@…iam.gserviceaccount.com) as a
              Restricted user on the property, then use this button. Google currently refuses new service accounts
              (&quot;email not found&quot;), so Connect with Google is recommended.
            </p>
            <button type="submit" value="service_account" className="mt-1 rounded border border-slate-300 px-3 py-1 hover:bg-slate-100">Add with service account</button>
          </details>
          {message && formFor === "search_console" && <p className="text-sm text-slate-700">{message}</p>}
        </form>
      )}

      {manageable.length > 0 && (
        <form className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-sm" onSubmit={(e) => {
          e.preventDefault();
          setFormFor("dataforseo");
          const f = new FormData(e.currentTarget);
          const form = e.currentTarget;
          const target = String(f.get("brand_id"));
          const { keywords, errors } = parseKeywords(String(f.get("keywords") ?? ""));
          if (errors.length) { setMessage(errors.join(" ")); return; }
          const budget = String(f.get("budget") ?? "").trim();
          const hidden = brand && brand.id !== target ? ` Switch the brand at the top to ${brandName(target)} to see it.` : "";
          void act(() => api("/api/v1/integrations", { method: "POST", body: JSON.stringify({
            brand_id: target, integration_key: "dataforseo",
            external_account_id: String(f.get("domain") ?? "").trim(), display_name: f.get("name"),
            login_ref: f.get("login_ref"), secret_ref: f.get("secret_ref"), keywords,
            monthly_budget_usd: budget ? Number(budget) : null,
          }) }), `DataForSEO added to ${brandName(target)}. Use Test connection next.${hidden}`, "dataforseo").then((ok) => {
            if (ok) form.reset();
          });
        }}>
          <h2 className="font-medium">Track keyword rankings (DataForSEO)</h2>
          <p className="text-xs text-slate-500">
            Checks each keyword&apos;s Google position once a day. Rankings can&apos;t be fetched for past days, so tracking
            starts today. Calls stop for the month when the budget is reached. One keyword per line:
            keyword | country | device, e.g. &quot;esim türkei | Germany | mobile&quot;. Country can be a name or a
            two-letter code; device is desktop (default) or mobile. Searches use the country&apos;s main language
            (German for Germany); add a fourth column such as &quot;| en&quot; to change it.
          </p>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            <select name="brand_id" required defaultValue={brand?.id ?? manageable[0]?.id} className="rounded border border-slate-300 px-2 py-1">
              {manageable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
            <input name="domain" required placeholder="Brand domain, e.g. etravelsim.com" className="rounded border border-slate-300 px-2 py-1" />
            <input name="name" placeholder="Display name" className="rounded border border-slate-300 px-2 py-1" />
            <input name="login_ref" required placeholder="Login: gsm:projects/…/secrets/dataforseo-login/versions/latest" className="rounded border border-slate-300 px-2 py-1" />
            <input name="secret_ref" required placeholder="Password: gsm:projects/…/secrets/dataforseo-password/versions/latest" className="rounded border border-slate-300 px-2 py-1" />
            <input name="budget" type="number" min={1} max={1000} placeholder="Monthly budget US$ (default 50)" className="rounded border border-slate-300 px-2 py-1" />
          </div>
          <textarea name="keywords" required rows={5} placeholder={"europe esim | US | desktop\njapan esim | IN | mobile"}
            className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs" />
          <button type="submit" className="rounded bg-slate-900 px-3 py-1 text-white">Start tracking</button>
          {message && formFor === "dataforseo" && <p className="text-sm text-slate-700">{message}</p>}
        </form>
      )}
    </section>
  );
}
