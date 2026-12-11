"use client";

import Script from "next/script";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { api, ApiError } from "@/lib/api";

const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
const DEV_LOGIN = process.env.NEXT_PUBLIC_DEV_LOGIN === "1";

type GoogleId = {
  accounts: { id: {
    initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void;
    renderButton: (el: HTMLElement, o: Record<string, string>) => void;
  } };
};

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");

  const signIn = useCallback(async (path: string, body: unknown) => {
    setError(null);
    try {
      await api(path, { method: "POST", body: JSON.stringify(body) });
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? "Your account has not been invited yet." : "Sign-in failed.");
    }
  }, [router]);

  const onGoogleLoaded = useCallback(() => {
    const google = (window as unknown as { google?: GoogleId }).google;
    const el = document.getElementById("google-button");
    if (!google || !el) return;
    google.accounts.id.initialize({
      client_id: GOOGLE_CLIENT_ID,
      callback: (r) => void signIn("/api/v1/auth/google", { credential: r.credential }),
    });
    google.accounts.id.renderButton(el, { theme: "outline", size: "large", text: "signin_with" });
  }, [signIn]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50">
      <div className="w-96 rounded-lg border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="mb-1 text-xl font-semibold">Marketing OS</h1>
        <p className="mb-6 text-sm text-slate-500">Sign in with your company Google account.</p>
        {GOOGLE_CLIENT_ID ? (
          <>
            <Script src="https://accounts.google.com/gsi/client" strategy="afterInteractive" onLoad={onGoogleLoaded} />
            <div id="google-button" />
          </>
        ) : (
          <p className="text-sm text-amber-700">Google sign-in is not configured yet.</p>
        )}
        {DEV_LOGIN && (
          <form className="mt-6 space-y-2 border-t border-slate-200 pt-4"
            onSubmit={(e) => { e.preventDefault(); void signIn("/api/v1/auth/dev-login", { email }); }}>
            <label className="block text-xs font-medium uppercase text-slate-500" htmlFor="dev-email">Dev login</label>
            <input id="dev-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded border border-slate-300 px-2 py-1 text-sm" placeholder="you@matrix.in" />
            <button type="submit" className="w-full rounded bg-slate-900 px-3 py-1.5 text-sm text-white">Sign in (dev)</button>
          </form>
        )}
        {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}
      </div>
    </main>
  );
}
