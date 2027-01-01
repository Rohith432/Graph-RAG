import { useSyncExternalStore } from "react";

export const VIEWS = ["ask", "graph", "documents", "inspect"] as const;
export type View = (typeof VIEWS)[number];
export interface Route {
  view: View;
  sub: string | null;
  params: URLSearchParams;
}

/** `#/graph?entity=e1` -> {view: "graph", sub: null, params}; `#/inspect/cache` -> {view: "inspect", sub: "cache"}. */
export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?", 2);
  const [first, sub] = path.split("/");
  const view = VIEWS.find((v) => v === first) ?? "ask";
  return { view, sub: sub || null, params: new URLSearchParams(query) };
}

export const graphLink = (params: { entity?: string; community?: string; edge?: string }) => `#/graph?${new URLSearchParams(params)}`;

const subscribe = (cb: () => void) => {
  addEventListener("hashchange", cb);
  return () => removeEventListener("hashchange", cb);
};
export const useRoute = (): Route => parseRoute(useSyncExternalStore(subscribe, () => location.hash));
