const KEY = "graphrag-token";

/** Reads `#token=...` from a URL fragment, or null when the fragment is an ordinary route. */
export function tokenFromHash(hash: string): string | null {
  if (!hash.startsWith("#token=")) return null;
  const value = new URLSearchParams(hash.slice(1).replaceAll("+", "%2B")).get("token")?.trim();
  return value || null;
}

/** Moves a token from the address bar to sessionStorage and removes it from the URL and this history entry. */
export function takeToken(): string | null {
  if (location.hash.startsWith("#token=")) {
    const token = tokenFromHash(location.hash);
    history.replaceState(null, "", `${location.pathname}${location.search}#/ask`);
    if (token) saveToken(token);
  }
  return sessionStorage.getItem(KEY);
}

export const saveToken = (token: string) => sessionStorage.setItem(KEY, token);
export const clearToken = () => sessionStorage.removeItem(KEY);
