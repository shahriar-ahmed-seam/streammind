import React from "react";
import { Movie, trackEvent } from "../services/api";
import { Star, Play, Heart, Plus, Check } from "lucide-react";
import { posterArt, genreChip } from "../lib/poster";
import { useToast } from "./ui/Toast";

interface MovieCardProps {
  movie: Movie;
  userId: string;
  rank?: number;
  index?: number;
}

const MovieCard: React.FC<MovieCardProps> = ({ movie, userId, rank, index = 0 }) => {
  const [liked, setLiked] = React.useState(false);
  const [inList, setInList] = React.useState(false);
  const [clicked, setClicked] = React.useState(false);
  const { notify } = useToast();
  const art = React.useMemo(
    () => posterArt(movie.movie_id, movie.title),
    [movie.movie_id, movie.title]
  );

  const matchPct = Math.round((movie.score ?? 0) * 100);

  const handleOpen = () => {
    if (!clicked) {
      setClicked(true);
      trackEvent("click_movie", userId, movie.movie_id, {
        metadata: { rank: rank ?? 0 },
      });
    }
  };

  const handlePlay = (e: React.MouseEvent) => {
    e.stopPropagation();
    trackEvent("watch_movie", userId, movie.movie_id, { watchDurationSec: 120 });
    notify(`Playing “${movie.title}”`, "success");
  };

  const handleLike = (e: React.MouseEvent) => {
    e.stopPropagation();
    const next = !liked;
    setLiked(next);
    trackEvent("rate_movie", userId, movie.movie_id, { rating: next ? 5 : 3 });
    notify(next ? `Added to your taste profile` : `Removed rating`, next ? "success" : "info");
  };

  const handleList = (e: React.MouseEvent) => {
    e.stopPropagation();
    setInList((p) => !p);
    notify(inList ? "Removed from My List" : "Added to My List", "info");
  };

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={handleOpen}
      onKeyDown={(e) => e.key === "Enter" && handleOpen()}
      style={{ animationDelay: `${Math.min(index, 12) * 40}ms` }}
      className="group relative rounded-2xl overflow-hidden cursor-pointer
        bg-ink-800 ring-1 ring-white/[0.06] shadow-card
        transition-all duration-300 ease-out
        hover:-translate-y-1.5 hover:shadow-card-hover hover:ring-white/[0.12]
        focus:outline-none focus:ring-2 focus:ring-brand-500/60 animate-fade-up"
    >
      {/* Poster */}
      <div
        className="relative h-52 flex items-center justify-center overflow-hidden"
        style={{ background: art.gradient }}
      >
        {/* texture + vignette */}
        <div className="absolute inset-0 opacity-30 mix-blend-overlay bg-[radial-gradient(circle_at_30%_20%,rgba(255,255,255,0.6),transparent_45%)]" />
        <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent" />

        <span className="font-display text-6xl font-extrabold text-white/90 drop-shadow-lg select-none">
          {art.monogram}
        </span>

        {/* Match score */}
        <div className="absolute top-2.5 right-2.5 z-10">
          <div className="pill bg-black/45 backdrop-blur-md text-emerald-300 ring-1 ring-emerald-400/20">
            {matchPct}% match
          </div>
        </div>

        {/* Rank */}
        {rank != null && (
          <div className="absolute top-2.5 left-2.5 z-10 pill bg-black/45 backdrop-blur-md text-white ring-1 ring-white/15">
            #{rank}
          </div>
        )}

        {/* Hover actions */}
        <div className="absolute inset-0 z-20 flex items-center justify-center gap-2 opacity-0 group-hover:opacity-100 bg-black/40 backdrop-blur-[2px] transition-opacity duration-200">
          <button
            onClick={handlePlay}
            aria-label="Play"
            className="w-12 h-12 rounded-full bg-white text-ink-900 flex items-center justify-center shadow-lg hover:scale-110 active:scale-95 transition-transform"
          >
            <Play className="w-5 h-5 ml-0.5" fill="currentColor" />
          </button>
          <button
            onClick={handleList}
            aria-label="Add to list"
            className="w-10 h-10 rounded-full bg-white/15 text-white ring-1 ring-white/30 flex items-center justify-center hover:bg-white/25 active:scale-95 transition"
          >
            {inList ? <Check className="w-5 h-5" /> : <Plus className="w-5 h-5" />}
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="p-3.5">
        <div className="flex items-start justify-between gap-2">
          <h3
            className="font-semibold text-slate-100 text-sm leading-snug line-clamp-2"
            title={movie.title}
          >
            {movie.title}
          </h3>
          <button
            onClick={handleLike}
            aria-label="Like"
            className={`shrink-0 p-1.5 rounded-full transition-colors ${
              liked
                ? "text-rose-400 bg-rose-500/10"
                : "text-slate-500 hover:text-rose-400 hover:bg-rose-500/10"
            }`}
          >
            <Heart className="w-4 h-4" fill={liked ? "currentColor" : "none"} />
          </button>
        </div>

        <div className="flex flex-wrap gap-1 mt-2 min-h-[20px]">
          {movie.genres.slice(0, 2).map((g) => (
            <span key={g} className={`pill ${genreChip(g)}`}>
              {g}
            </span>
          ))}
          {movie.year ? (
            <span className="pill bg-white/[0.04] text-slate-400 ring-1 ring-white/10">
              {movie.year}
            </span>
          ) : null}
        </div>

        <div className="flex items-center justify-between mt-3">
          <div className="flex items-center gap-0.5 text-amber-400">
            {Array.from({ length: 5 }).map((_, i) => (
              <Star
                key={i}
                className="w-3 h-3"
                fill={i < Math.round((movie.avg_rating ?? 0) || movie.score * 5) ? "currentColor" : "none"}
              />
            ))}
          </div>
          {movie.avg_rating ? (
            <span className="text-[11px] font-mono text-slate-400">
              {movie.avg_rating.toFixed(1)}
            </span>
          ) : null}
        </div>
      </div>
    </div>
  );
};

export default MovieCard;
