import { Film, TrendingUp } from "lucide-react";
import { Reveal } from "./Reveal";

const picks = [
  { t: "Neon Horizon", g: "Sci-Fi", s: 0.98 },
  { t: "The Quiet Hour", g: "Drama", s: 0.94 },
  { t: "Deep Current", g: "Thriller", s: 0.91 },
  { t: "Paper Cities", g: "Indie", s: 0.88 }
];

export function Showcase() {
  return (
    <section className="relative py-16">
      <div className="glow-orb left-1/4 top-10 h-[360px] w-[360px] bg-cortex/30" />
      <div className="container-x">
        <Reveal>
          <div className="relative mx-auto max-w-5xl overflow-hidden rounded-3xl border border-white/10 bg-ink-900/70 shadow-[0_40px_120px_-30px_rgba(244,63,94,0.5)]">
            <div className="flex items-center gap-2 border-b border-white/5 px-5 py-3.5">
              <span className="h-3 w-3 rounded-full bg-red-400/80" />
              <span className="h-3 w-3 rounded-full bg-amber-400/80" />
              <span className="h-3 w-3 rounded-full bg-emerald-400/80" />
              <span className="ml-3 text-xs text-white/40">
                StreamMind · Serving dashboard
              </span>
              <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse-slow" />
                live · 12.4k req/s
              </span>
            </div>

            <div className="grid gap-6 p-6 md:grid-cols-[1fr_240px]">
              <div>
                <div className="mb-3 flex items-center gap-2 text-sm text-white/60">
                  <Film className="h-4 w-4 text-cortex-light" />
                  Recommended for user <span className="text-white/90">u_10427</span>
                </div>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {picks.map((p) => (
                    <div
                      key={p.t}
                      className="group rounded-xl border border-white/5 bg-ink-800/60 p-3 transition-colors hover:border-cortex/40"
                    >
                      <div className="aspect-[3/4] rounded-lg bg-gradient-to-br from-cortex/30 via-ink-700 to-cortex-cyan/20" />
                      <div className="mt-2 truncate text-xs font-medium text-white/90">
                        {p.t}
                      </div>
                      <div className="flex items-center justify-between text-[10px] text-white/40">
                        <span>{p.g}</span>
                        <span className="text-cortex-light">
                          {(p.s * 100).toFixed(0)}%
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex flex-col gap-3">
                <div className="rounded-xl border border-white/5 bg-ink-800/60 p-4">
                  <div className="flex items-center gap-2 text-xs text-white/50">
                    <TrendingUp className="h-4 w-4 text-emerald-400" /> CTR (24h)
                  </div>
                  <div className="mt-1 font-display text-3xl font-bold text-white">
                    18.7%
                  </div>
                  <div className="text-[11px] text-emerald-400">
                    +3.2% vs control
                  </div>
                </div>
                <div className="rounded-xl border border-white/5 bg-ink-800/60 p-4">
                  <div className="text-xs text-white/50">P99 latency</div>
                  <div className="mt-1 font-display text-3xl font-bold text-white">
                    42<span className="text-lg text-white/40">ms</span>
                  </div>
                  <div className="text-[11px] text-white/40">
                    retrieve + rank
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}
