import React, { useState } from "react";
import {
  HelpCircle,
  ChevronDown,
  ChevronUp,
  Filter,
  FileText,
  Bot,
  Zap,
  Bell,
  ArrowRight,
  TrendingUp,
  ShieldAlert,
} from "lucide-react";

export default function HowItWorksBanner() {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className="overflow-hidden rounded-2xl border border-cyan-500/30 bg-gradient-to-r from-slate-900/90 via-slate-900/70 to-slate-900/90 shadow-lg shadow-cyan-950/20 backdrop-blur-sm">
      {/* Intestazione cliccabile per aprire/chiudere */}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex w-full items-center justify-between px-5 py-4 text-left transition hover:bg-slate-800/40"
      >
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-cyan-500/40 bg-cyan-500/10 text-cyan-300">
            <HelpCircle className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">
                Come Funziona IPO & Micro-Cap AI Scouter?
              </h3>
              <span className="rounded-full border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                Guida & Metodologia
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-400">
              Pipeline autonoma a 5 fasi: dallo screening fondamentale all'Auto-Pilot di simulazione ordini.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-400">
          <span className="hidden sm:inline">{isOpen ? "Nascondi guida" : "Mostra spiegazione dettagliata"}</span>
          {isOpen ? <ChevronUp className="h-4 w-4 text-cyan-400" /> : <ChevronDown className="h-4 w-4 text-cyan-400" />}
        </div>
      </button>

      {/* Contenuto espanso con le 5 fasi */}
      {isOpen && (
        <div className="border-t border-slate-800/80 bg-slate-950/40 px-5 py-5 text-xs text-slate-300">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-5">
            {/* Step 1 */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-cyan-300">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-cyan-500/20 text-[10px]">1</span>
                <Filter className="h-4 w-4" />
                <span>Radar &amp; Funnel</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
                Pre-filtra <strong className="text-slate-200">36 candidati/giorno</strong> (IPO Finnhub, Radar SEC live &amp; rotazione 7gg) con calo post-IPO <strong className="text-slate-200">&ge; 15%</strong>, ricavi YoY positivi, <strong className="text-slate-200">runway &gt; 12m</strong> e zero debiti tossici.
              </p>
            </div>

            {/* Step 2 */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-indigo-300">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-500/20 text-[10px]">2</span>
                <FileText className="h-4 w-4" />
                <span>Alternative Data</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
                Scarica dalla <strong className="text-slate-200">SEC EDGAR</strong> i moduli <strong className="text-slate-200">Form 4</strong> (acquisti dei dirigenti) e <strong className="text-slate-200">8-K</strong> (nuovi brevetti/accordi). Scansiona le offerte di lavoro (ATS Careers) per captare espansioni prima delle trimestrali.
              </p>
            </div>

            {/* Step 3 */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-purple-300">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-purple-500/20 text-[10px]">3</span>
                <Bot className="h-4 w-4" />
                <span>Dibattito 4 Agenti</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
                I top 6 finalisti passano ai 4 agenti AI: <strong className="text-emerald-400">Bull</strong> (catalizzatori), <strong className="text-rose-400">Bear</strong> (diluizione/rischi), <strong className="text-amber-400">Auditor</strong> (contro-verifica) e <strong className="text-purple-300">Giudice</strong> (score 1–100).
              </p>
            </div>

            {/* Step 4 */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-emerald-300">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500/20 text-[10px]">4</span>
                <Zap className="h-4 w-4" />
                <span>Paper Auto-Pilot</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
                Con score <strong className="text-emerald-400">&ge; 75</strong> alloca ticket dinamici (<strong className="text-slate-200">€80 / €115 / €150</strong>, max 4/settore) dal budget €1.000: <strong className="text-emerald-300">TP1 +20%</strong> Free-Ride (50% + SL 0%), <strong className="text-cyan-300">TP2 +45%</strong>, <strong className="text-amber-300">Trailing -8% (da +15%)</strong>, <strong className="text-rose-400">SL -18%</strong>, Time-Stop 30gg &amp; Profit-Stall Exit 21gg.
              </p>
            </div>

            {/* Step 5 */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-amber-300">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-amber-500/20 text-[10px]">5</span>
                <Bell className="h-4 w-4" />
                <span>Telegram & Cloud</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
                Gira su <strong className="text-slate-200">GitHub Actions a PC spento</strong>. Notifica su Telegram briefing mattutino, nuovi ordini e uscite TP/SL, aggiornando la dashboard online con equity e P&amp;L.
              </p>
            </div>
          </div>

          {/* Domande Frequenti & Regole Chiave */}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800/80 bg-slate-900/40 p-3 text-[11px]">
            <div className="flex items-center gap-2 text-slate-300">
              <ShieldAlert className="h-4 w-4 text-amber-400 shrink-0" />
              <span>
                <strong>Perché max 10 ordini al mese?</strong> Disciplina di portafoglio: evita l'over-trading su titoli rischiosi e concentra il budget (€1.000) solo sulle asimmetrie a più alta convinzione.
              </span>
            </div>
            <div className="flex items-center gap-2 text-slate-400">
              <TrendingUp className="h-4 w-4 text-emerald-400 shrink-0" />
              <span><strong>TP1 "Free Ride" &amp; Stall Exit:</strong> a +20% incassa metà quota e sposta SL a 0%; dopo 21gg in utile stabile (7gg senza nuovi massimi) ruota il capitale.</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
