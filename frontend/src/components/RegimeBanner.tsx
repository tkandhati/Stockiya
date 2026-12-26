import { ShieldAlert, ShieldCheck } from 'lucide-react'
import type { Regime } from '../types'
import { fmtPct } from '../api'

/**
 * Compact numeric Market Regime bar (Nifty 100 vs 50d MA).
 * Promotes BUYs in all regimes; clearly warns on RED MARKET (Regime OFF).
 */
export function RegimeBanner({ regime }: { regime?: Regime }) {
  if (!regime) return null

  if (regime.passed) {
    return (
      <div className="mt-5 flex flex-wrap items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-900">
        <ShieldCheck className="h-4 w-4 flex-shrink-0 text-emerald-700" />
        <span className="font-mono text-xs font-bold uppercase tracking-wide">
          GREEN MARKET · REGIME ON
        </span>
        <span className="ml-auto flex flex-wrap items-center gap-3 font-mono text-xs text-emerald-800">
          {regime.checks.map((c) => (
            <span key={c.symbol}>
              {c.symbol}: {c.gap_pct != null ? fmtPct(c.gap_pct) : c.reason}
            </span>
          ))}
        </span>
      </div>
    )
  }

  return (
    <div className="mt-5 flex flex-wrap items-center gap-3 rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-950">
      <ShieldAlert className="h-4 w-4 flex-shrink-0 text-rose-700" />
      <span className="font-mono text-xs font-bold uppercase tracking-wide text-rose-800">
        RED MARKET · REGIME OFF (CAUTION)
      </span>
      <span className="ml-auto flex flex-wrap items-center gap-3 font-mono text-xs text-rose-800">
        {regime.checks.map((c) => (
          <span key={c.symbol}>
            {c.symbol}: {c.gap_pct != null ? fmtPct(c.gap_pct) : c.reason}
          </span>
        ))}
      </span>
    </div>
  )
}
