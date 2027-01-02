import type { Theme } from "./theme";

// One outline per entity type, shared by the canvas and the legend, so colour is never the only cue.
// Points are x,y pairs in [-1, 1]. No points means a circle.
interface Look {
  points?: number[];
  light: string;
  dark: string;
}

const regular = (sides: number, turn = -Math.PI / 2) =>
  Array.from({ length: sides }, (_, i) => turn + (i * 2 * Math.PI) / sides).flatMap((a) => [Math.cos(a), Math.sin(a)]);
const star = Array.from({ length: 10 }, (_, i) => -Math.PI / 2 + (i * Math.PI) / 5).flatMap((a, i) => {
  const r = i % 2 ? 0.48 : 1;
  return [r * Math.cos(a), r * Math.sin(a)];
});

const LOOKS: Record<string, Look> = {
  PERSON: { light: "#2347a8", dark: "#8fb0ff" },
  ORGANIZATION: { points: [-0.9, -0.9, 0.9, -0.9, 0.9, 0.9, -0.9, 0.9], light: "#9a4f00", dark: "#f0a45a" },
  LOCATION: { points: [0, -1, 1, 0.85, -1, 0.85], light: "#1c7a4d", dark: "#6ccb98" },
  PRODUCT: { points: regular(6, 0), light: "#7a3fa0", dark: "#c99beb" },
  TECHNOLOGY: { points: [0, -1, 1, 0, 0, 1, -1, 0], light: "#00738a", dark: "#5cc4d8" },
  PROJECT: { points: [-1, 0.75, -0.45, -0.75, 1, -0.75, 0.45, 0.75], light: "#b0306a", dark: "#f08cb8" },
  EVENT: { points: star, light: "#856900", dark: "#dcc04a" },
  WORK: { points: [-0.75, -1, 0.3, -1, 0.75, -0.5, 0.75, 1, -0.75, 1], light: "#4e5d6c", dark: "#a9b8c6" },
  CONCEPT: { points: [-0.35, -1, 0.35, -1, 0.35, -0.35, 1, -0.35, 1, 0.35, 0.35, 0.35, 0.35, 1, -0.35, 1, -0.35, 0.35, -1, 0.35, -1, -0.35, -0.35, -0.35], light: "#6b4a2f", dark: "#c9a27e" },
};
const UNKNOWN: Look = { points: regular(8, Math.PI / 8), light: "#5a6670", dark: "#9aa7b0" };

export const lookOf = (type: string) => LOOKS[type] ?? UNKNOWN;
export const colourOf = (type: string, theme: Theme) => lookOf(type)[theme];

/** Largest communities get a number and a colour; the number is also written beside the name. */
export const GROUP_COLOURS: Record<Theme, string[]> = {
  light: ["#2347a8", "#9a4f00", "#1c7a4d", "#7a3fa0", "#00738a", "#b0306a", "#856900", "#6b4a2f"],
  dark: ["#8fb0ff", "#f0a45a", "#6ccb98", "#c99beb", "#5cc4d8", "#f08cb8", "#dcc04a", "#c9a27e"],
};
export const NO_GROUP: Record<Theme, string> = { light: "#7b8790", dark: "#7f8d97" };
