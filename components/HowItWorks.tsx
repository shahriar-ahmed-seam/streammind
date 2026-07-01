import { Reveal } from "./Reveal";

const steps = [
  {
    n: "01",
    title: "Ingest events",
    body: "Watches, clicks, ratings and searches stream into Kafka topics in real time from the API and dashboard."
  },
  {
    n: "02",
    title: "Update features",
    body: "Consumers compute fresh features into the Redis online store while Feast versions batch features offline."
  },
  {
    n: "03",
    title: "Retrieve candidates",
    body: "The Two-Tower model embeds the user; FAISS returns the top 500 nearest items in under a millisecond."
  },
  {
    n: "04",
    title: "Rank & serve",
    body: "A LightGBM ranker scores each candidate on affinity, recency and popularity, returning the top 20 picks."
  }
];

export function HowItWorks() {
  return (
    <section id="how" className="relative py-28">
      <div className="container-x">
        <Reveal className="max-w-2xl">
          <span className="text-sm font-semibold uppercase tracking-[0.2em] text-cortex-light">
            The architecture
          </span>
          <h2 className="mt-4 font-display text-4xl font-bold tracking-tight sm:text-5xl">
            From raw event to ranked pick in four hops.
          </h2>
        </Reveal>

        <div className="mt-16 grid gap-px overflow-hidden rounded-3xl border border-white/10 bg-white/5 md:grid-cols-2 lg:grid-cols-4">
          {steps.map((s, i) => (
            <Reveal
              key={s.n}
              delay={i * 0.1}
              className="group bg-ink-900/60 p-8 transition-colors hover:bg-ink-800/60"
            >
              <div className="font-display text-5xl font-bold text-white/10 transition-colors group-hover:text-cortex/40">
                {s.n}
              </div>
              <h3 className="mt-4 font-display text-lg font-semibold">
                {s.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-white/55">
                {s.body}
              </p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
