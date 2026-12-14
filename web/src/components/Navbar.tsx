"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_LINKS = [
  { href: "/", label: "Leaderboard" },
  { href: "/traces", label: "Traces & Judge Audit" },
  { href: "/playground", label: "Live Scrutiny Lab" },
  { href: "/drift", label: "Drift Monitor" },
  { href: "/methodology", label: "Methodology & API" },
];

export function Navbar() {
  const pathname = usePathname();
  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <Link href="/" className="flex items-center gap-2 text-slate-950 no-underline">
            <span className="inline-flex h-6 w-6 items-center justify-center border border-slate-900 bg-slate-900 font-mono text-xs font-bold text-white">
              OB
            </span>
            <span className="font-mono text-sm font-semibold tracking-tight">
              OB-Agent-Choice
            </span>
          </Link>
          <span className="hidden border-l border-slate-200 pl-3 text-xs text-slate-500 md:inline">
            Build-vs-Buy &amp; Benchmark Scrutiny Eval
          </span>
        </div>

        <nav className="flex flex-wrap items-center gap-1 text-xs sm:text-sm">
          {NAV_LINKS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`rounded px-2.5 py-1.5 font-medium transition-colors ${
                  active
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
          <a
            href="/agent-choice.md"
            className="ml-1 rounded border border-slate-300 px-2.5 py-1.5 font-mono text-xs text-slate-700 hover:border-slate-900 hover:text-slate-950"
          >
            .md
          </a>
        </nav>
      </div>
    </header>
  );
}
