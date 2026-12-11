export type BrandAccess = {
  id: string;
  slug: string;
  name: string;
  base_currency: string;
  reporting_currency: string;
  timezone: string;
  roles: string[];
  permissions: string[];
};
export type Me = { id: string; email: string; name: string; brands: BrandAccess[] };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function readCookie(name: string, cookie: string = typeof document === "undefined" ? "" : document.cookie) {
  const hit = cookie.split(";").map((c) => c.trim()).find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : undefined;
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (UNSAFE.has(method)) {
    const csrf = readCookie("mos_csrf");
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const res = await fetch(path, { ...init, method, headers, credentials: "same-origin" });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, String(detail));
  }
  return (await res.json()) as T;
}

export function hasPermission(me: Me | null, permission: string, brandId?: string): boolean {
  if (!me) return false;
  return me.brands.some((b) => (!brandId || b.id === brandId) && b.permissions.includes(permission));
}
