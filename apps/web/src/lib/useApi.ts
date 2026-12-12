"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "./api";

export type Loaded<T> = { path: string; data?: T; error?: string } | null;

/**
 * What a page shows for `path`, given the last finished request. While a new request is in flight the
 * previous data stays on screen (marked loading) instead of the page going blank; an error only shows
 * for the path it belongs to.
 */
export function viewOf<T>(last: Loaded<T>, keep: T | undefined, path: string | null) {
  const done = last !== null && last.path === path;
  return {
    data: done ? last.data : keep,
    error: done ? (last.error ?? null) : null,
    loading: path !== null && !done,
  };
}

/** GETs `path` (null: nothing to load yet). Returns the data, an error message, and whether a load is running. */
export function useApi<T>(path: string | null, failure: string) {
  const [last, setLast] = useState<Loaded<T>>(null);
  const [keep, setKeep] = useState<T | undefined>(undefined);

  useEffect(() => {
    if (path === null) return;
    let cancelled = false;
    api<T>(path).then(
      (d) => {
        if (cancelled) return;
        setKeep(d);
        setLast({ path, data: d });
      },
      (e: unknown) => !cancelled && setLast({ path, error: e instanceof ApiError ? e.message : failure }),
    );
    return () => {
      cancelled = true;
    };
  }, [path, failure]);

  return viewOf(last, keep, path);
}
