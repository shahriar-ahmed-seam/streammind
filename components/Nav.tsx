"use client";

import { useEffect, useState } from "react";
import { Activity, Github, Menu, X } from "lucide-react";

const links = [
  { href: "#features", label: "Platform" },
  { href: "#how", label: "Architecture" },
  { href: "#scale", label: "Scale" },
  { href: "#start", label: "Get started" }
];

export function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`fixed inset-x-0 top-0 z-50 transition-all duration-500 ${
        scrolled ? "py-3" : "py-5"
      }`}
    >
      <div className="container-x">
        <nav
          className={`flex items-center justify-between rounded-2xl px-4 py-3 transition-all duration-500 ${
            scrolled ? "glass shadow-2xl" : "bg-transparent"
          }`}
        >
          <a href="#top" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cortex to-cortex-cyan shadow-lg shadow-cortex/40">
              <Activity className="h-5 w-5 text-white" />
            </span>
            <span className="font-display text-lg font-semibold tracking-tight">
              StreamMind <span className="text-cortex-light">Ultra</span>
            </span>
          </a>

          <div className="hidden items-center gap-8 md:flex">
            {links.map((l) => (
              <a
                key={l.href}
                href={l.href}
                className="text-sm text-white/70 transition-colors hover:text-white"
              >
                {l.label}
              </a>
            ))}
          </div>

          <div className="hidden items-center gap-3 md:flex">
            <a
              href="https://github.com/shahriar-ahmed-seam/streammind"
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-2 text-sm text-white/70 transition-colors hover:text-white"
            >
              <Github className="h-4 w-4" /> Star
            </a>
            <a href="#start" className="btn-primary !px-5 !py-2.5">
              Deploy it
            </a>
          </div>

          <button
            className="md:hidden"
            onClick={() => setOpen((v) => !v)}
            aria-label="Toggle menu"
          >
            {open ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
          </button>
        </nav>

        {open && (
          <div className="glass mt-2 flex flex-col gap-1 rounded-2xl p-4 md:hidden">
            {links.map((l) => (
              <a
                key={l.href}
                href={l.href}
                onClick={() => setOpen(false)}
                className="rounded-xl px-4 py-3 text-sm text-white/80 hover:bg-white/5"
              >
                {l.label}
              </a>
            ))}
            <a href="#start" className="btn-primary mt-2">
              Deploy it
            </a>
          </div>
        )}
      </div>
    </header>
  );
}
