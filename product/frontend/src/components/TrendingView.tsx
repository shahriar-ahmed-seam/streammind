import React from "react";
import { Movie, getTrending, trackEvent } from "../services/api";
import { posterArt, genreChip } from "../lib/poster";
import { Flame, Play, TrendingUp } from "lucide-react";

interface TrendingViewProps {
  userId: string;
}

const TrendingView: React.FC<TrendingViewProps> = ({ userId }) => {
  const [items, setItems] = React.useState<Movie[]>([]);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    let alive = true;
    setLoading(true);
    getTrending(30)
      .then((r) => alive && setItems(r.movies ?? []))
      .catch(() => alive && setItems([]))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, []);

  const maxScore = Math.max(...items.map((i) => i.score || 0), 1);

  return (
    <section className="space-y-6">
      <div className="flex items-center gap-3">
        <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-orange-500 to-rose-500 flex items-center justify-center shadow-[0_8px_24px_-8px_rgba(244,63,94,0.7)]">
          <Flame className="w-5 h-5 text-white" />
        </div>
        <div>
          <h1 className="font-display text-2xl font-bold text-white">Trending Now</h1>
          <p className="text-sm text-slate-400">
            Real-time popularity from the streaming event pipeline.
          </p>
        </div>
      </div>

      {loading ? (
        <div className="space-y-2">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="h-16 rounded-2xl skeleton" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 text-center">
          <TrendingUp className="w-8 h-8 text-slate-600 mb-3" />
          <p className="text-slate-300 font-medium">No trending data yet</p>
          <p className="text-slate-500 text-sm mt-1">
            Trending scores build up as users interact with the catalogue.
          </p>
        </div>
      ) : (
        <ol className="space-y-2">
          {items.map((item, i) => {
            const art = posterArt(item.movie_id, item.title);
            const pct = ((item.score || 0) / maxScore) * 100;
            return (
              <li
                key={item.movie_id}
                style={{ animationDelay: `${Math.min(i, 14) * 30}ms` }}
                className="group glass rounded-2xl px-4 py-3 flex items-center gap-4 hover:ring-white/[0.14] transition-all animate-fade-up"
              >
                <span
                  className={`font-display text-xl font-extrabold w-8 text-center ${
                    i < 3 ? "text-gradient" : "text-slate-600"
                  }`}
                >
                  {i + 1}
                </span>

                <div
                  className="w-12 h-12 rounded-xl flex items-center justify-center text-white font-display font-bold shrink-0 shadow-md"
                  style={{ background: art.gradient }}
                >
                  {art.monogram}
                </div>

                <div className="flex-1 min-w-0">
                  <p className="text-sm font-semibold text-slate-100 truncate">
                    {item.title || `Movie #${item.movie_id}`}
                  </p>
                  <div className="flex items-center gap-1.5 mt-1">
                    {item.genres?.slice(0, 2).map((g) => (
                      <span key={g} className={`pill ${genreChip(g)}`}>
                        {g}
                      </span>
                    ))}
                  </div>
                </div>

                {/* popularity meter */}
                <div className="hidden sm:flex items-center gap-2 w-36">
                  <div className="flex-1 h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-orange-400 to-rose-500"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <span className="text-[11px] font-mono text-slate-500 w-9 text-right">
                    {(item.score || 0).toFixed(1)}
                  </span>
                </div>

                <button
                  onClick={() =>
                    trackEvent("watch_movie", userId, item.movie_id, {
                      watchDurationSec: 90,
                    })
                  }
                  aria-label="Play"
                  className="w-9 h-9 rounded-full bg-white/[0.06] text-slate-300 ring-1 ring-white/10 flex items-center justify-center opacity-0 group-hover:opacity-100 hover:bg-white hover:text-ink-900 transition-all"
                >
                  <Play className="w-4 h-4 ml-0.5" fill="currentColor" />
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
};

export default TrendingView;
