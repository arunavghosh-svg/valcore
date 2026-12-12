"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";

export type Me = {
  user: { id: string; email: string; full_name: string; permissions: string[]; roles: string[]; mfa_enabled: boolean; is_super_admin: boolean; job_title?: string };
  tenant: { id: string; name: string; slug: string };
  idle_timeout_minutes: number;
};

const MeCtx = createContext<{ me: Me | null; can: (p: string) => boolean; reload: () => void }>({ me: null, can: () => false, reload: () => {} });

export function MeProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const reload = useCallback(() => {
    api.get<Me>("/auth/me").then(setMe).catch(() => {});
  }, []);
  useEffect(reload, [reload]);
  const can = (p: string) => !!me?.user.permissions.includes(p);
  return <MeCtx.Provider value={{ me, can, reload }}>{children}</MeCtx.Provider>;
}

export const useMe = () => useContext(MeCtx);

/** Fetch helper with loading/error state and manual refresh. */
export function useApi<T = any>(url: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const load = useCallback(() => {
    if (!url) return;
    setLoading(true);
    api
      .get<T>(url)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, ...deps]);
  useEffect(load, [load]);
  return { data, error, loading, reload: load, setData };
}
