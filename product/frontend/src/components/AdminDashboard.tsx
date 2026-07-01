import React from "react";
import { getHealth, getTrending, HealthResponse } from "../services/api";
import MetricsChart from "./MetricsChart";
import {
  Activity,
  Database,
  Zap,
  TrendingUp,
  AlertCircle,
  CheckCircle2,
  Cpu,
  Info,
} from "lucide-react";

interface StatCardProps {
  label: string;
  value: string | number;
  icon: React.ReactNode;
  ok?: boolean;
  sub?: string;
  accent?: string;
}

const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  icon,
  ok,
  sub,
  accent = "from-brand-500/20 to-brand-500/5 text-brand-300",
}) => (
  <div className="glass rounded-2xl p-5 flex items-start gap-4 hover:ring-white/[0.12] transition-all">
    <div className={`p-2.5 rounded-xl bg-gradient-to-br ${accent}`}>{icon}</div>
    <div className="min-w-0">
      <p className="text-[11px] uppercase tracking-wide text-slate-500 font-medium">
        {label}
      </p>
      <p className="text-xl font-bold text-slate-100 mt-0.5 truncate">{value}</p>
      {sub && <p className="text-xs text-slate-500 mt-0.5">{sub}</p>}
    </div>
    {ok !== undefined && (
      <div className="ml-auto">
        {ok ? (
          <CheckCircle2 className="w-5 h-5 text-emerald-400" />
        ) : (
          <AlertCircle className="w-5 h-5 text-rose-400" />
        )}
      </div>
    )}
  </div>
);

// ── Simulated time-series (frontend has no direct Prometheus query API) ──────────
function mockLatency(points = 24) {
  const now = Date.now();
  return Array.from({ length: points }).map((_, i) => ({
    time: new Date(now - (points - i) * 60_000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    }),
    p50: +(7 + Math.random() * 5).toFixed(1),
    p99: +(35 + Math.random() * 28).toFixed(1),
  }));
}

function mockRps(points = 24) {
  const now = Date.now();
  return Array.from({ length: points }).map((_, i) => ({
    time: new Date(now - (points - i) * 60_000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    }),
    rps: 28 + Math.round(Math.random() * 42),
  }));
}

const AB_DATA = [
  { variant: "matrix_factorization", ctr: 0.072, impressions: 14200 },
  { variant: "two_tower", ctr: 0.089, impressions: 14500 },
  { variant: "hybrid", ctr: 0.094, impressions: 14100 },
];

const AdminDashboard: React.FC = () => {
  const [health, setHealth] = React.useState<HealthResponse | null>(null);
  const [trendingCount, setTrendingCount] = React.useState(0);
  const [latencyData] = React.useState(mockLatency);
  const [rpsData] = React.useState(mockRps);

  React.useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
    getTrending(50)
      .then((r) => setTrendingCount(r.count ?? r.movies.length))
      .catch(() => {});
  }, []);

  const isHealthy = health?.status === "healthy";

  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-white">
            System Dashboard
          </h1>
          <p className="text-sm text-slate-400">
            Live service health and recommendation performance.
          </p>
        </div>
        <div className="flex items-center gap-1.5 text-xs text-slate-500 glass rounded-lg px-3 py-1.5">
          <Info className="w-3.5 h-3.5" />
          Time-series below are simulated; wire Grafana for production data.
        </div>
      </div>

      {/* Stat cards (live) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Service Status"
          value={health ? (isHealthy ? "Healthy" : "Degraded") : "Checking…"}
          icon={<Activity className="w-5 h-5" />}
          ok={health ? isHealthy : undefined}
          sub="recommendation-service"
          accent="from-emerald-500/20 to-emerald-500/5 text-emerald-300"
        />
        <StatCard
          label="Models Loaded"
          value={health?.models_loaded ? "Ready" : "Not loaded"}
          icon={<Cpu className="w-5 h-5" />}
          ok={health?.models_loaded}
          sub="ranking + retrieval"
        />
        <StatCard
          label="FAISS Index"
          value={health?.faiss_ready ? `${health.index_size} vectors` : "Offline"}
          icon={<Zap className="w-5 h-5" />}
          ok={health?.faiss_ready}
          sub="HNSW · 128-d"
          accent="from-accent-500/20 to-accent-500/5 text-accent-400"
        />
        <StatCard
          label="Trending Items"
          value={trendingCount}
          icon={<TrendingUp className="w-5 h-5" />}
          sub="from event stream"
          accent="from-orange-500/20 to-rose-500/5 text-orange-300"
        />
      </div>

      {/* Redis row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard
          label="Redis Feature Store"
          value={health?.redis_connected ? "Connected" : "Disconnected"}
          icon={<Database className="w-5 h-5" />}
          ok={health?.redis_connected}
          sub="online features + cache"
          accent="from-rose-500/20 to-rose-500/5 text-rose-300"
        />
        <StatCard
          label="Active Experiment"
          value="ranking_model"
          icon={<Activity className="w-5 h-5" />}
          sub="3 variants · MD5 bucketed"
          accent="from-violet-500/20 to-fuchsia-500/5 text-violet-300"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <MetricsChart
          title="Recommendation Latency"
          type="line"
          data={latencyData}
          xKey="time"
          lines={[
            { key: "p50", color: "#22d3ee", label: "p50" },
            { key: "p99", color: "#f43f5e", label: "p99" },
          ]}
          yLabel="ms"
        />
        <MetricsChart
          title="Requests per Second"
          type="line"
          data={rpsData}
          xKey="time"
          lines={[{ key: "rps", color: "#6366f1", label: "RPS" }]}
          yLabel="req/s"
        />
      </div>

      <MetricsChart
        title="A/B Test — CTR by Variant (ranking_model)"
        type="bar"
        data={AB_DATA.map((d) => ({
          variant: d.variant,
          "CTR %": +(d.ctr * 100).toFixed(2),
        }))}
        xKey="variant"
        lines={[{ key: "CTR %", color: "#8b5cf6", label: "CTR (%)" }]}
        height={220}
      />
    </section>
  );
};

export default AdminDashboard;
