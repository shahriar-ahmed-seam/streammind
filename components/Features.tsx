import {
  Boxes,
  Database,
  FlaskConical,
  GitBranch,
  Radio,
  Search
} from "lucide-react";
import { Reveal } from "./Reveal";

const features = [
  {
    icon: Boxes,
    title: "Two-stage recommender",
    body: "A Two-Tower + Matrix Factorization retriever generates candidates; a LightGBM / deep ranker scores P(click) to return the top 20.",
    accent: "from-cortex to-cortex-glow"
  },
  {
    icon: Radio,
    title: "Real-time personalization",
    body: "Apache Kafka streams every watch, click, and rating into the feature store — updating recommendations in milliseconds.",
    accent: "from-cortex-cyan to-amber-500"
  },
  {
    icon: Search,
    title: "Vector similarity search",
    body: "User and item embeddings live in a FAISS index for sub-millisecond approximate nearest-neighbor retrieval at scale.",
    accent: "from-rose-400 to-pink-500"
  },
  {
    icon: Database,
    title: "Online + offline feature store",
    body: "Feast serves low-latency features from Redis while versioning batch-computed training data in PostgreSQL and Parquet.",
    accent: "from-fuchsia-500 to-cortex"
  },
  {
    icon: FlaskConical,
    title: "A/B testing engine",
    body: "Run champion/challenger experiments with deterministic traffic splits and live click-through-rate tracking per variant.",
    accent: "from-amber-400 to-orange-500"
  },
  {
    icon: GitBranch,
    title: "Full MLOps stack",
    body: "MLflow experiment tracking, DVC data versioning, and Airflow DAGs orchestrate retraining, embeddings, and deployment.",
    accent: "from-orange-400 to-rose-500"
  }
];

export function Features() {
  return (
    <section id="features" className="relative py-28">
      <div className="bg-grid absolute inset-0 -z-10" />
      <div className="container-x">
        <Reveal className="max-w-2xl">
          <span className="text-sm font-semibold uppercase tracking-[0.2em] text-cortex-light">
            The platform
          </span>
          <h2 className="mt-4 font-display text-4xl font-bold tracking-tight sm:text-5xl">
            A recommender built like the big leagues.
          </h2>
        </Reveal>

        <div className="mt-16 grid gap-6 md:grid-cols-2 lg:grid-cols-3">
          {features.map((f, i) => (
            <Reveal key={f.title} delay={(i % 3) * 0.1}>
              <div className="glass card-hover group h-full rounded-3xl p-7">
                <div
                  className={`flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br ${f.accent} shadow-lg`}
                >
                  <f.icon className="h-6 w-6 text-white" />
                </div>
                <h3 className="mt-5 font-display text-xl font-semibold">
                  {f.title}
                </h3>
                <p className="mt-3 text-sm leading-relaxed text-white/60">
                  {f.body}
                </p>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
