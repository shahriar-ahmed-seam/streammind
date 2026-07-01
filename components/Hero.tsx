"use client";

import Image from "next/image";
import { motion } from "framer-motion";
import { ArrowRight, Gauge, Sparkles } from "lucide-react";

const HERO_IMG =
  "https://images.unsplash.com/photo-1644088379091-d574269d422f?q=85&w=2600&auto=format&fit=crop";

export function Hero() {
  return (
    <section
      id="top"
      className="relative flex min-h-[100svh] items-center overflow-hidden"
    >
      <div className="absolute inset-0 -z-20">
        <Image
          src={HERO_IMG}
          alt="Abstract real-time data streams"
          fill
          priority
          sizes="100vw"
          className="object-cover object-center"
        />
      </div>
      <div className="absolute inset-0 -z-10 bg-gradient-to-b from-ink-950/70 via-ink-950/85 to-ink-950" />
      <div className="absolute inset-0 -z-10 bg-gradient-to-r from-ink-950 via-transparent to-transparent" />
      <div className="glow-orb -left-20 top-24 h-[340px] w-[340px] bg-cortex/40" />
      <div className="glow-orb right-0 top-40 h-[300px] w-[300px] bg-cortex-cyan/30" />

      <div className="container-x relative z-10 pt-28">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
          className="max-w-3xl"
        >
          <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-4 py-1.5 text-xs font-medium text-white/80 backdrop-blur">
            <Sparkles className="h-3.5 w-3.5 text-cortex-light" />
            Two-stage retrieval · Real-time feature pipelines
          </span>

          <h1 className="mt-6 font-display text-5xl font-bold leading-[1.05] tracking-tight sm:text-6xl lg:text-7xl">
            Recommendations at
            <br />
            the <span className="gradient-text">speed of thought.</span>
          </h1>

          <p className="mt-6 max-w-xl text-lg leading-relaxed text-white/70">
            StreamMind Ultra is a Netflix-grade recommendation engine. It
            blends a two-tower retriever, a gradient-boosted ranker, and
            real-time Kafka pipelines to serve personalized picks in
            milliseconds — with full MLOps under the hood.
          </p>

          <div className="mt-9 flex flex-wrap items-center gap-4">
            <a href="#start" className="btn-primary">
              Explore the platform <ArrowRight className="h-4 w-4" />
            </a>
            <a href="#how" className="btn-ghost">
              See the architecture
            </a>
          </div>

          <div className="mt-10 flex flex-wrap items-center gap-x-8 gap-y-3 text-sm text-white/55">
            <span className="inline-flex items-center gap-2">
              <Gauge className="h-4 w-4 text-cortex-cyan" /> Sub-millisecond ANN
              search
            </span>
            <span className="inline-flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full bg-cortex-cyan" /> Kafka
              streaming
            </span>
            <span className="inline-flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full bg-cortex-cyan" /> MLflow
              + Airflow + DVC
            </span>
          </div>
        </motion.div>
      </div>

      <div className="absolute bottom-8 left-1/2 -translate-x-1/2">
        <div className="flex h-10 w-6 items-start justify-center rounded-full border border-white/20 p-1.5">
          <motion.span
            className="h-2 w-1 rounded-full bg-white/70"
            animate={{ y: [0, 10, 0] }}
            transition={{ duration: 1.6, repeat: Infinity }}
          />
        </div>
      </div>
    </section>
  );
}
