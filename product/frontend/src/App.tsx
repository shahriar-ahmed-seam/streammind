import React from "react";
import RecommendationGrid from "./components/RecommendationGrid";
import TrendingView from "./components/TrendingView";
import AdminDashboard from "./components/AdminDashboard";
import { ToastProvider } from "./components/ui/Toast";
import { getHealth } from "./services/api";
import {
  Clapperboard,
  Sparkles,
  Flame,
  LayoutDashboard,
  User,
  Search,
} from "lucide-react";

type Tab = "recommendations" | "trending" | "dashboard";

const NAV: Array<{ id: Tab; label: string; icon: React.ReactNode }> = [
  { id: "recommendations", label: "For You", icon: <Sparkles className="w-[18px] h-[18px]" /> },
  { id: "trending", label: "Trending", icon: <Flame className="w-[18px] h-[18px]" /> },
  { id: "dashboard", label: "Dashboard", icon: <LayoutDashboard className="w-[18px] h-[18px]" /> },
];

function App() {
  const [activeTab, setActiveTab] = React.useState<Tab>("recommendations");
  const [userId, setUserId] = React.useState("1");
  const [draftUserId, setDraftUserId] = React.useState("1");
  const [online, setOnline] = React.useState<boolean | null>(null);

  React.useEffect(() => {
    let alive = true;
    const check = () =>
      getHealth()
        .then((h) => alive && setOnline(h.status === "healthy"))
        .catch(() => alive && setOnline(false));
    check();
    const id = window.setInterval(check, 15_000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const handleUserSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setUserId(draftUserId.trim() || "1");
    setActiveTab("recommendations");
  };

  return (
    <ToastProvider>
      <div className="min-h-screen flex">
        {/* ── Sidebar ───────────────────────────────────────────── */}
        <aside className="hidden lg:flex flex-col w-64 shrink-0 border-r border-white/[0.06] bg-ink-900/60 backdrop-blur-xl">
          <div className="h-16 flex items-center gap-2.5 px-6 border-b border-white/[0.06]">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-brand-500 to-glow-fuchsia flex items-center justify-center shadow-glow">
              <Clapperboard className="w-5 h-5 text-white" />
            </div>
            <div className="leading-tight">
              <p className="font-display font-bold text-white text-[15px]">
                StreamMind
              </p>
              <p className="text-[10px] uppercase tracking-[0.2em] text-brand-300">
                Ultra
              </p>
            </div>
          </div>

          <nav className="flex-1 p-4 space-y-1">
            {NAV.map((item) => (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  activeTab === item.id
                    ? "bg-gradient-to-r from-brand-600/30 to-brand-500/10 text-white ring-1 ring-brand-500/30"
                    : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.04]"
                }`}
              >
                <span
                  className={
                    activeTab === item.id ? "text-brand-300" : "text-slate-500"
                  }
                >
                  {item.icon}
                </span>
                {item.label}
              </button>
            ))}
          </nav>

          <div className="p-4 border-t border-white/[0.06]">
            <div className="glass rounded-xl p-3 flex items-center gap-2.5">
              <span
                className={`w-2 h-2 rounded-full ${
                  online === null
                    ? "bg-slate-500"
                    : online
                    ? "bg-emerald-400 animate-pulse-ring"
                    : "bg-rose-500"
                }`}
              />
              <div className="leading-tight">
                <p className="text-[11px] text-slate-400">API status</p>
                <p className="text-xs font-semibold text-slate-200">
                  {online === null
                    ? "Checking…"
                    : online
                    ? "Operational"
                    : "Unreachable"}
                </p>
              </div>
            </div>
          </div>
        </aside>

        {/* ── Main column ───────────────────────────────────────── */}
        <div className="flex-1 min-w-0 flex flex-col">
          {/* Topbar */}
          <header className="sticky top-0 z-30 h-16 flex items-center justify-between gap-4 px-4 sm:px-8 border-b border-white/[0.06] bg-ink-950/70 backdrop-blur-xl">
            {/* Mobile brand + tabs */}
            <div className="flex items-center gap-2 lg:hidden">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-glow-fuchsia flex items-center justify-center">
                <Clapperboard className="w-4 h-4 text-white" />
              </div>
              <span className="font-display font-bold text-white">StreamMind</span>
            </div>

            <nav className="hidden lg:flex items-center gap-1 text-sm text-slate-500">
              <Search className="w-4 h-4" />
              <span>Discover intelligent recommendations</span>
            </nav>

            {/* User selector */}
            <form onSubmit={handleUserSubmit} className="flex items-center gap-2">
              <div className="flex items-center gap-2 glass rounded-xl px-3 py-1.5">
                <User className="w-4 h-4 text-slate-500" />
                <input
                  type="text"
                  value={draftUserId}
                  onChange={(e) => setDraftUserId(e.target.value)}
                  placeholder="User ID"
                  aria-label="User ID"
                  className="w-20 bg-transparent text-sm text-slate-100 outline-none placeholder-slate-600"
                />
              </div>
              <button type="submit" className="btn-primary">
                View
              </button>
            </form>
          </header>

          {/* Mobile nav tabs */}
          <div className="lg:hidden flex items-center gap-1 px-4 py-2 border-b border-white/[0.06] overflow-x-auto">
            {NAV.map((item) => (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium whitespace-nowrap transition-colors ${
                  activeTab === item.id
                    ? "bg-brand-500/20 text-brand-200"
                    : "text-slate-400 hover:bg-white/[0.04]"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </div>

          {/* Content */}
          <main className="flex-1 px-4 sm:px-8 py-6 sm:py-8 max-w-[1400px] w-full mx-auto">
            {activeTab === "recommendations" && (
              <RecommendationGrid userId={userId} />
            )}
            {activeTab === "trending" && <TrendingView userId={userId} />}
            {activeTab === "dashboard" && <AdminDashboard />}
          </main>

          <footer className="px-8 py-5 border-t border-white/[0.06] text-center">
            <p className="text-xs text-slate-600">
              StreamMind Ultra · Two-stage neural recommendation engine ·
              FAISS · Kafka · MLflow
            </p>
          </footer>
        </div>
      </div>
    </ToastProvider>
  );
}

export default App;
