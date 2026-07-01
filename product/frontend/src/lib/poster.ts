/**
 * Deterministic poster art generation.
 *
 * The dataset (MovieLens) ships no poster imagery, so we synthesise a stable,
 * visually rich gradient + monogram for every title. The same movie always
 * renders the same art, which makes the catalogue feel designed rather than
 * random.
 */

const PALETTES: Array<[string, string, string]> = [
  ["#6366f1", "#8b5cf6", "#d946ef"], // indigo → violet → fuchsia
  ["#0ea5e9", "#6366f1", "#8b5cf6"], // sky → indigo → violet
  ["#06b6d4", "#0ea5e9", "#6366f1"], // cyan → sky → indigo
  ["#f43f5e", "#ec4899", "#8b5cf6"], // rose → pink → violet
  ["#f59e0b", "#f43f5e", "#8b5cf6"], // amber → rose → violet
  ["#10b981", "#06b6d4", "#6366f1"], // emerald → cyan → indigo
  ["#8b5cf6", "#6366f1", "#22d3ee"], // violet → indigo → cyan
  ["#ef4444", "#f59e0b", "#facc15"], // red → amber → yellow
  ["#14b8a6", "#0ea5e9", "#8b5cf6"], // teal → sky → violet
  ["#a855f7", "#ec4899", "#f43f5e"], // purple → pink → rose
];

function hashString(input: string): number {
  let hash = 0;
  for (let i = 0; i < input.length; i++) {
    hash = (hash << 5) - hash + input.charCodeAt(i);
    hash |= 0;
  }
  return Math.abs(hash);
}

export interface PosterArt {
  gradient: string;
  angle: number;
  monogram: string;
  glow: string;
}

export function posterArt(movieId: string, title?: string): PosterArt {
  const seed = hashString(movieId || title || "x");
  const palette = PALETTES[seed % PALETTES.length];
  const angle = 110 + (seed % 60);
  const monogram = (title?.trim()?.[0] ?? "🎬").toUpperCase();
  return {
    gradient: `linear-gradient(${angle}deg, ${palette[0]} 0%, ${palette[1]} 55%, ${palette[2]} 100%)`,
    angle,
    monogram,
    glow: palette[1],
  };
}

/** Map a genre to a consistent accent chip style (dark theme). */
export function genreChip(genre: string): string {
  const map: Record<string, string> = {
    Action: "bg-red-500/15 text-red-300 ring-1 ring-red-500/20",
    Adventure: "bg-orange-500/15 text-orange-300 ring-1 ring-orange-500/20",
    Comedy: "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/20",
    Drama: "bg-sky-500/15 text-sky-300 ring-1 ring-sky-500/20",
    Horror: "bg-slate-200/10 text-slate-200 ring-1 ring-white/15",
    Romance: "bg-pink-500/15 text-pink-300 ring-1 ring-pink-500/20",
    "Sci-Fi": "bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-500/20",
    Thriller: "bg-orange-500/15 text-orange-300 ring-1 ring-orange-500/20",
    Documentary: "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/20",
    Animation: "bg-violet-500/15 text-violet-300 ring-1 ring-violet-500/20",
    Crime: "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/20",
    Fantasy: "bg-fuchsia-500/15 text-fuchsia-300 ring-1 ring-fuchsia-500/20",
    Mystery: "bg-purple-500/15 text-purple-300 ring-1 ring-purple-500/20",
    Children: "bg-teal-500/15 text-teal-300 ring-1 ring-teal-500/20",
    Musical: "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/20",
  };
  return map[genre] ?? "bg-white/[0.06] text-slate-300 ring-1 ring-white/10";
}
