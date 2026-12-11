"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, type BrandAccess, type Me } from "./api";

type SessionState = {
  me: Me | null;
  brand: BrandAccess | null; // null = all brands (consolidated)
  setBrandSlug: (slug: string) => void;
  period: string;
  setPeriod: (p: string) => void;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
};

const Ctx = createContext<SessionState | null>(null);
const BRAND_KEY = "mos.brand";

export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [brandSlug, setBrandSlugState] = useState<string>("all");
  const [period, setPeriod] = useState("last_30");

  const refresh = useCallback(async () => {
    try {
      const data = await api<Me>("/api/v1/me");
      const saved = window.localStorage.getItem(BRAND_KEY);
      if (saved) setBrandSlugState(saved);
      setMe(data);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
      else throw e;
    }
  }, [router]);

  useEffect(() => {
    let cancelled = false;
    api<Me>("/api/v1/me").then(
      (data) => {
        if (cancelled) return;
        const saved = window.localStorage.getItem(BRAND_KEY);
        if (saved) setBrandSlugState(saved);
        setMe(data);
      },
      (e: unknown) => {
        if (!cancelled && e instanceof ApiError && e.status === 401) router.replace("/login");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [router]);

  const setBrandSlug = useCallback((slug: string) => {
    setBrandSlugState(slug);
    window.localStorage.setItem(BRAND_KEY, slug);
  }, []);

  const logout = useCallback(async () => {
    await api("/api/v1/auth/logout", { method: "POST" });
    router.replace("/login");
  }, [router]);

  const brand = useMemo(() => {
    if (!me) return null;
    if (me.brands.length === 1) return me.brands[0];
    return me.brands.find((b) => b.slug === brandSlug) ?? null;
  }, [me, brandSlug]);

  const value = useMemo(
    () => ({ me, brand, setBrandSlug, period, setPeriod, refresh, logout }),
    [me, brand, setBrandSlug, period, refresh, logout],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): SessionState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession must be used inside SessionProvider");
  return v;
}
