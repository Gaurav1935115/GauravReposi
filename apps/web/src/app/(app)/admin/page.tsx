"use client";

import { useEffect, useState } from "react";
import { api, ApiError, hasPermission } from "@/lib/api";
import { useSession } from "@/lib/session";

type UserRow = { id: string; email: string; name: string; status: string; roles_by_brand: Record<string, string[]> };

async function loadAdminData(canManage: boolean): Promise<{ users: UserRow[]; killSwitch: boolean }> {
  const [users, ks] = await Promise.all([
    canManage ? api<UserRow[]>("/api/v1/admin/users") : Promise.resolve([]),
    api<{ kill_switch: boolean }>("/api/v1/system/kill-switch"),
  ]);
  return { users, killSwitch: ks.kill_switch };
}

const ROLES = ["viewer", "analyst", "editor", "specialist", "marketing_manager", "executive", "admin", "owner"];

export default function AdminPage() {
  const { me } = useSession();
  const [users, setUsers] = useState<UserRow[]>([]);
  const [email, setEmail] = useState("");
  const [killSwitch, setKillSwitch] = useState<boolean | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const canManage = hasPermission(me, "users.manage");
  const canKill = hasPermission(me, "system.kill_switch");
  const managedBrands = (me?.brands ?? []).filter((b) => b.permissions.includes("users.manage"));

  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    void loadAdminData(canManage).then(({ users: u, killSwitch: k }) => {
      if (cancelled) return;
      setUsers(u);
      setKillSwitch(k);
    });
    return () => {
      cancelled = true;
    };
  }, [me, canManage, reloadKey]);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMessage(null);
    try {
      await fn();
      setMessage(ok);
      setReloadKey((k) => k + 1);
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : "Something went wrong");
    }
  };

  const toggleRole = (u: UserRow, brandId: string, role: string) => {
    const current = new Set(u.roles_by_brand[brandId] ?? []);
    if (current.has(role)) current.delete(role);
    else current.add(role);
    void run(() => api(`/api/v1/admin/users/${u.id}/brands/${brandId}/roles`, {
      method: "PUT", body: JSON.stringify({ roles: [...current] }),
    }), "Roles updated");
  };

  if (!me) return null;
  return (
    <section className="space-y-8">
      <h1 className="text-2xl font-semibold">Administration</h1>
      {message && <p role="status" className="text-sm text-slate-700">{message}</p>}

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-medium">Emergency kill switch</h2>
        <p className="mb-3 text-sm text-slate-500">
          When on, every automated external action is suspended. It starts on and stays on until an owner turns it off.
        </p>
        <div className="flex items-center gap-3">
          <span className={`rounded px-2 py-0.5 text-xs font-semibold ${killSwitch ? "bg-red-100 text-red-700" : "bg-green-100 text-green-700"}`}>
            {killSwitch === null ? "…" : killSwitch ? "ON — actions suspended" : "OFF — approved actions may run"}
          </span>
          {canKill && killSwitch !== null && (
            <button type="button" className="rounded border border-slate-300 px-2 py-1 text-sm hover:bg-slate-100"
              onClick={() => void run(() => api("/api/v1/system/kill-switch", {
                method: "POST", body: JSON.stringify({ enabled: !killSwitch }),
              }), "Kill switch updated")}>
              Turn {killSwitch ? "off" : "on"}
            </button>
          )}
        </div>
      </div>

      {canManage && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 font-medium">Users and roles</h2>
          <form className="mb-4 flex gap-2" onSubmit={(e) => {
            e.preventDefault();
            void run(() => api("/api/v1/admin/users", { method: "POST", body: JSON.stringify({ email }) }), "User invited");
            setEmail("");
          }}>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
              placeholder="name@matrix.in" className="w-72 rounded border border-slate-300 px-2 py-1 text-sm" />
            <button type="submit" className="rounded bg-slate-900 px-3 py-1 text-sm text-white">Invite</button>
          </form>
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <th className="py-2">User</th>
                {managedBrands.map((b) => <th key={b.id} className="py-2">{b.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-b border-slate-100 align-top">
                  <td className="py-2">{u.email}{u.id === me.id && <span className="ml-1 text-xs text-slate-400">(you)</span>}</td>
                  {managedBrands.map((b) => (
                    <td key={b.id} className="py-2">
                      <div className="flex flex-wrap gap-1">
                        {ROLES.map((r) => {
                          const on = (u.roles_by_brand[b.id] ?? []).includes(r);
                          return (
                            <button key={r} type="button" disabled={u.id === me.id} onClick={() => toggleRole(u, b.id, r)}
                              className={`rounded px-1.5 py-0.5 text-xs ${on ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-500"} disabled:opacity-50`}>
                              {r.replace("_", " ")}
                            </button>
                          );
                        })}
                      </div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
