export const FONT_PX = 12;
export const LABEL_MAX_PX = 130;

export interface LabelSpot {
  id: string;
  text: string;
  x: number; // centre of the node on the screen
  y: number; // lower edge of the node on the screen
  rank: number; // higher is placed first
}

/** Ids of the labels to draw: the best connected first, each only where it covers no label that is already placed. */
export function labelsThatFit(spots: LabelSpot[], first: string | null = null): Set<string> {
  const order = [...spots].sort((a, b) => Number(b.id === first) - Number(a.id === first) || b.rank - a.rank || a.text.localeCompare(b.text));
  const placed: { left: number; right: number; y: number }[] = [];
  const out = new Set<string>();
  for (const s of order) {
    const half = Math.min(LABEL_MAX_PX, s.text.length * FONT_PX * 0.55) / 2 + 3;
    const [left, right] = [s.x - half, s.x + half];
    if (placed.some((p) => left < p.right && right > p.left && Math.abs(s.y - p.y) < FONT_PX * 1.3)) continue;
    placed.push({ left, right, y: s.y });
    out.add(s.id);
  }
  return out;
}
