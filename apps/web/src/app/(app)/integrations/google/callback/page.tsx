"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Connection } from "@/lib/integrations";
import { useSession } from "@/lib/session";

/** Google sends the person here after "Connect with Google"; we hand the one-time code to the API. */
function Finish() {
  const params = useSearchParams();
  const { me } = useSession();
  const sent = useRef(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!me || sent.current) return;
    sent.current = true; // a code works once; don't post it twice
    const error = params.get("error");
    const code = params.get("code");
    const state = params.get("state");
    if (error || !code || !state) {
      // Deferred so the state update doesn't run synchronously inside the effect.
      queueMicrotask(() => setResult({
        ok: false,
        text: error === "access_denied" ? "Google access wasn't granted, so nothing was connected." : "Google didn't return a sign-in code. Try again.",
      }));
      return;
    }
    api<Connection>("/api/v1/integrations/google/finish", {
      method: "POST",
      body: JSON.stringify({ code, state, redirect_uri: `${window.location.origin}/integrations/google/callback` }),
    }).then(
      (c) => setResult({
        ok: true,
        text: `Connected ${c.external_account_id}${c.google_account ? ` with ${c.google_account}` : ""}. Use Test connection and then Refresh now on its card.`,
      }),
      (e: unknown) => setResult({ ok: false, text: e instanceof ApiError ? e.message : "Connecting failed. Try again." }),
    );
  }, [me, params]);

  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Connect Search Console</h1>
      <p role="status" className={`text-sm ${result ? (result.ok ? "text-green-800" : "text-red-700") : "text-slate-600"}`}>
        {result ? result.text : "Finishing the connection…"}
      </p>
      {result && <Link href="/integrations" className="text-sm underline">Back to Integrations</Link>}
    </section>
  );
}

export default function GoogleCallbackPage() {
  return (
    <Suspense fallback={null}>
      <Finish />
    </Suspense>
  );
}
