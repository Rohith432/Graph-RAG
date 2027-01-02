import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

export const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Loads when `key` changes. Keeps the previous data while reloading. A null key loads nothing. */
export function useLoad<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [state, setState] = useState<{ key: string | null; data: T | null; error: string | null; loading: boolean }>({
    key: null,
    data: null,
    error: null,
    loading: true,
  });
  const [turn, setTurn] = useState(0);
  const latest = useRef(load);
  latest.current = load;
  useEffect(() => {
    if (key === null) return;
    const ctl = new AbortController();
    setState((s) => ({ ...s, loading: true }));
    latest.current(ctl.signal).then(
      (data) => !ctl.signal.aborted && setState({ key, data, error: null, loading: false }),
      (e) => !ctl.signal.aborted && setState({ key, data: null, error: messageOf(e), loading: false }),
    );
    return () => ctl.abort();
  }, [key, turn]);
  const reload = useCallback(() => setTurn((t) => t + 1), []);
  return { data: key === null ? null : state.data, error: key === null ? null : state.error, loading: key !== null && (state.loading || state.key !== key), reload };
}

export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function useMedia(query: string): boolean {
  const subscribe = useCallback(
    (cb: () => void) => {
      const list = matchMedia(query);
      list.addEventListener("change", cb);
      return () => list.removeEventListener("change", cb);
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => matchMedia(query).matches);
}
