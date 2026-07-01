import React from "react";
import { Movie, RecommendResponse, getRecommendations } from "../services/api";
import MovieCard from "./MovieCard";
import SkeletonCard from "./ui/SkeletonCard";
import {
  RefreshCw,
  Zap,
  Sparkles,
  Database,
  AlertCircle,
  Layers,
} from "lucide-react";

interface RecommendationGridProps {
  userId: string;
}

const VARIANT_LABEL: Record<string, string> = {
  two_tower: "Two-Tower Retrieval",
  matrix_factorization: "Matrix Factorization",
  hybrid: "Hybrid Ensemble",
};

const RecommendationGrid: React.FC<RecommendationGridProps> = ({ userId }) => {
  const [resp, setResp] = React.useState<RecommendResponse | null>(null);
  const [movies, setMovies] = React.useState<Movie[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const fetchRecs = React.useCallback(async () => {
    if (!userId.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getRecommendations(userId, 20);
      setResp(data);
      setMovies(data.recommendations ?? []);
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ??
          err?.message ??
          "Unable to reach the recommendation service."
      );
      setMovies([]);
      setResp(null);
    } finally {
      setLoading(false);
    }
  }, [userId]);

  React.useEffect(() => {
    fetchRecs();
  }, [fetchRecs]);

  return (
    <section className="space-y-6">
      {/* Hero banner */}
      <div className="relative overflow-hidden rounded-3xl glass p-6 sm:p-8">
        <div className="absolute inset-0 bg-aurora opacity-80 pointer-events-none" />
        <div className="relative flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-brand-300 text-xs font-semibold tracking-wider uppercase mb-2">
              <Sparkles className="w-3.5 h-3.5" />
              Personalized for you
            </div>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-white">
              Picks for <span className="text-gradient">User {userId}</span>
            </h1>
            <p className="text-sm text-slate-400 mt-1.5 max-w-lg">
              Ranked in real time by a two-stage retrieval and ranking pipeline.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {resp && (
              <>
                <Stat
                  icon={<Layers className="w-3.5 h-3.5" />}
                  label="Model"
                  value={VARIANT_LABEL[resp.model_variant] ?? resp.model_variant}
                />
                <Stat
                  icon={<Zap className="w-3.5 h-3.5 text-amber-400" />}
                  label="Latency"
                  value={`${resp.latency_ms.toFixed(1)} ms`}
                />
                <Stat
                  icon={<Database className="w-3.5 h-3.5 text-accent-400" />}
                  label="Source"
                  value={resp.cache_hit ? "Cache" : "Live"}
                />
              </>
            )}
            <button onClick={fetchRecs} disabled={loading} className="btn-primary">
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="flex items-start gap-3 rounded-2xl bg-rose-500/10 ring-1 ring-rose-500/25 p-4 text-sm text-rose-200">
          <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold">Couldn’t load recommendations</p>
            <p className="text-rose-300/80 mt-0.5">{error}</p>
          </div>
        </div>
      )}

      {/* Loading skeletons */}
      {loading && (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
          {Array.from({ length: 10 }).map((_, i) => (
            <SkeletonCard key={i} />
          ))}
        </div>
      )}

      {/* Empty */}
      {!loading && !error && movies.length === 0 && (
        <div className="flex flex-col items-center justify-center py-20 text-center">
          <div className="w-14 h-14 rounded-2xl glass flex items-center justify-center mb-4">
            <Sparkles className="w-6 h-6 text-brand-400" />
          </div>
          <p className="text-slate-300 font-medium">No recommendations yet</p>
          <p className="text-slate-500 text-sm mt-1">
            Try a different user ID, or seed some interaction events first.
          </p>
        </div>
      )}

      {/* Grid */}
      {!loading && movies.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
          {movies.map((movie, i) => (
            <MovieCard
              key={movie.movie_id}
              movie={movie}
              rank={i + 1}
              index={i}
              userId={userId}
            />
          ))}
        </div>
      )}
    </section>
  );
};

const Stat: React.FC<{
  icon: React.ReactNode;
  label: string;
  value: string;
}> = ({ icon, label, value }) => (
  <div className="glass-strong rounded-xl px-3 py-1.5 flex items-center gap-2">
    {icon}
    <div className="leading-tight">
      <p className="text-[10px] uppercase tracking-wide text-slate-500">{label}</p>
      <p className="text-xs font-semibold text-slate-200">{value}</p>
    </div>
  </div>
);

export default RecommendationGrid;
