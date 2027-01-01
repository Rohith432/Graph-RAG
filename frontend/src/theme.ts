export type Theme = "light" | "dark";
const KEY = "graphrag-theme";

export function initialTheme(): Theme {
  const saved = localStorage.getItem(KEY);
  if (saved === "light" || saved === "dark") return saved;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export const applyTheme = (t: Theme) => {
  document.documentElement.dataset.theme = t;
};
export const saveTheme = (t: Theme) => localStorage.setItem(KEY, t);
export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
