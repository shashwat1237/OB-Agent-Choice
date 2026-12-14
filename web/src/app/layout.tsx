import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { Navbar } from "@/components/Navbar";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "OB-Agent-Choice — Agent Build-vs-Buy & Benchmark Scrutiny Evaluation",
  description:
    "Independent open benchmark evaluating whether AI agents make grounded build-vs-buy tooling decisions across brand blinding, ablations, adversarial vendor slop, and caveat detection.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${mono.variable}`}>
      <body className="min-h-screen font-sans antialiased">
        <Navbar />
        <main>{children}</main>
        <footer className="mt-16 border-t border-slate-200 bg-white py-6 text-xs text-slate-500">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 sm:px-6">
            <span>
              OB-Agent-Choice · Code MIT · Benchmark Data CC-BY-4.0 attributed to{" "}
              <a
                href="https://openbenchmarks.com"
                target="_blank"
                rel="noreferrer"
                className="underline hover:text-slate-900"
              >
                Openbenchmarks
              </a>
            </span>
            <span className="font-mono">
              Endpoints: /api/benchmarks · /agent-choice.md · /llms.txt · /openapi.json
            </span>
          </div>
        </footer>
      </body>
    </html>
  );
}
