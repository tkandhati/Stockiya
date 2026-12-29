import { Link } from 'react-router-dom'
import { fmtINR } from '../api'
import type { TechnicalMetrics } from '../types'

function fmtSigned(v: number | null | undefined, digits = 1, suffix = '%'): string {
  if (v == null || Number.isNaN(v)) return '—'
  return `${v >= 0 ? '+' : ''}${v.toFixed(digits)}${suffix}`
}

function fmtX(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return '—'
  return `${v.toFixed(digits)}x`
}

function tone(v: number | null | undefined, goodMin = 0): string {
  if (v == null) return 'text-slate-600'
  return v >= goodMin ? 'text-emerald-700' : 'text-rose-600'
}

/**
 * Click-to-inspect deterministic technical metrics grid (zero AI prose).
 * Shared by Persistent Active BUYs and Early-Accumulation Watchlist rows.
 */
export function TechnicalMetricsDrawer({
  symbol,
  metrics,
}: {
  symbol: string
  metrics?: TechnicalMetrics | null
}) {
  if (!metrics) {
    return (
      <div className="flex items-center justify-between bg-slate-50 px-4 py-3 text-xs text-slate-500">
        <span>No technical snapshot cached for this row yet (click Refresh).</span>
        <Link
          to={`/stock/${encodeURIComponent(symbol)}`}
          className="font-semibold text-slate-700 underline hover:text-amber-700"
        >
          6m chart →
        </Link>
      </div>
    )
  }

  const f = metrics.flags

  return (
    <div className="bg-slate-50/90 px-4 py-3.5 text-xs">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {/* Trend & Base Structure */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Structure &amp; Trend
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">MA20 / MA50</dt>
            <dd className="text-right text-slate-800">
              {metrics.ma20 != null ? fmtINR(metrics.ma20) : '—'} /{' '}
              {metrics.ma50 != null ? fmtINR(metrics.ma50) : '—'}
              {metrics.ma50_slope_pct != null && (
                <span className={`ml-1 ${tone(metrics.ma50_slope_pct, 0)}`}>
                  ({fmtSigned(metrics.ma50_slope_pct, 1)})
                </span>
              )}
            </dd>
            <dt className="text-slate-500">MA150 (vs / slp)</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.vs_ma150_pct, -5)}>
                {fmtSigned(metrics.vs_ma150_pct, 1)}
              </span>{' '}
              /{' '}
              <span className={tone(metrics.ma150_slope_pct, 0)}>
                {fmtSigned(metrics.ma150_slope_pct, 2)}
              </span>
            </dd>
            <dt className="text-slate-500">vs MA50 / 52w Pos</dt>
            <dd className="text-right text-slate-800">
              {fmtSigned(metrics.vs_ma50_pct, 1)} /{' '}
              {metrics.pos_52w_pct != null ? `${metrics.pos_52w_pct.toFixed(0)}%` : '—'}
            </dd>
            <dt className="text-slate-500">60d Base (dp / HL)</dt>
            <dd className="text-right text-slate-800">
              <span
                className={
                  metrics.base60_depth_pct != null && metrics.base60_depth_pct <= 28
                    ? 'text-emerald-700'
                    : 'text-rose-600'
                }
              >
                {metrics.base60_depth_pct != null ? `${metrics.base60_depth_pct.toFixed(1)}%` : '—'}
              </span>{' '}
              /{' '}
              <span
                className={
                  metrics.higher_low_60d === true
                    ? 'font-semibold text-emerald-700'
                    : metrics.higher_low_60d === false
                      ? 'text-rose-600'
                      : 'text-slate-500'
                }
              >
                {metrics.higher_low_60d === true
                  ? 'HL:1'
                  : metrics.higher_low_60d === false
                    ? 'HL:0'
                    : '—'}
              </span>
            </dd>
            <dt className="text-slate-500">20d Rng / ATR(14)</dt>
            <dd className="text-right text-slate-800">
              {metrics.range_20d_pct != null ? `${metrics.range_20d_pct.toFixed(1)}%` : '—'} /{' '}
              {metrics.atr_pct != null ? `${metrics.atr_pct.toFixed(2)}%` : '—'}
            </dd>
            <dt className="text-slate-500">20d / 60d Low</dt>
            <dd className="text-right text-slate-800">
              {metrics.lo20 != null ? fmtINR(metrics.lo20) : '—'} /{' '}
              {metrics.lo60 != null ? fmtINR(metrics.lo60) : metrics.hi20 != null ? fmtINR(metrics.hi20) : '—'}
            </dd>
          </dl>
        </div>

        {/* Volume & Cost Basis */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Volume &amp; Cost Basis
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">Vol / ADV50 (120d)</dt>
            <dd className="text-right text-slate-800">
              {fmtX(metrics.vol_ratio_50)}
              {metrics.vol_pctile_120 != null && (
                <span className={`ml-1 ${tone(metrics.vol_pctile_120, 80)}`}>
                  (P{metrics.vol_pctile_120.toFixed(0)})
                </span>
              )}
            </dd>
            <dt className="text-slate-500">5d:50d Dry-Up</dt>
            <dd className="text-right text-slate-800">{fmtX(metrics.vol_5_50)}</dd>
            <dt className="text-slate-500">Close Loc (UT)</dt>
            <dd className="text-right text-slate-800">
              {metrics.ut_ratio != null ? metrics.ut_ratio.toFixed(2) : '—'}
            </dd>
            <dt className="text-slate-500">AVWAP-90 (slp)</dt>
            <dd className="text-right text-slate-800">
              {metrics.avwap_90 != null ? fmtINR(metrics.avwap_90) : '—'}{' '}
              <span className={tone(metrics.avwap_90_slope, 0)}>
                ({fmtSigned(metrics.avwap_90_slope, 2)})
              </span>
            </dd>
            <dt className="text-slate-500">RS-60d / 120d</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.rs_60d, 0)}>
                {fmtSigned(metrics.rs_60d, 1)}
              </span>{' '}
              /{' '}
              <span className={tone(metrics.rs_120d, 0)}>
                {fmtSigned(metrics.rs_120d, 1)}
              </span>
            </dd>
            <dt className="text-slate-500">NSE Delivery %</dt>
            <dd className="text-right text-slate-800">
              {metrics.delivery_pct != null ? `${metrics.delivery_pct.toFixed(1)}%` : '—'}
            </dd>
          </dl>
        </div>

        {/* Accumulation Flow */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Accumulation Flow
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">OBV-20d</dt>
            <dd className={`text-right font-semibold ${tone(metrics.obv_20d, 0)}`}>
              {fmtSigned(metrics.obv_20d, 1)}
            </dd>
            <dt className="text-slate-500">OBV-90d</dt>
            <dd className={`text-right font-semibold ${tone(metrics.obv_90d, 0)}`}>
              {fmtSigned(metrics.obv_90d, 1)}
            </dd>
            <dt className="text-slate-500">UD-20d Ratio</dt>
            <dd className={`text-right ${tone(metrics.ud_20d, 1.0)}`}>
              {fmtX(metrics.ud_20d)}
            </dd>
            <dt className="text-slate-500">CMF-21d</dt>
            <dd className={`text-right ${tone(metrics.cmf_21d, 0)}`}>
              {fmtSigned(metrics.cmf_21d, 3, '')}
            </dd>
            <dt className="text-slate-500">A/D-30d / EWM10</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.ad_30d, 0)}>
                {fmtSigned(metrics.ad_30d, 1)}
              </span>{' '}
              / {fmtSigned(metrics.ewm_10, 2, '')}
            </dd>
            <dt
              className="text-slate-500"
              title="Read-only EOD volume regime from Open->Close buy share, Llorente C2 persistence, and 20d/120d turnover (never gates BUY/EXIT)"
            >
              Vol Regime (RO)
            </dt>
            <dd className="text-right">
              {metrics.vol_regime === 'accumulating' ? (
                <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-bold text-emerald-800">
                  ACCUM
                </span>
              ) : metrics.vol_regime === 'distributing' ? (
                <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-800">
                  DIST
                </span>
              ) : metrics.vol_regime === 'stable' ? (
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                  STABLE
                </span>
              ) : (
                <span className="text-slate-400">—</span>
              )}
              {metrics.intraday_buy_pct != null && (
                <span className="ml-1.5 text-slate-600">
                  {metrics.intraday_buy_pct.toFixed(0)}%
                </span>
              )}
              {metrics.llorente_c2 != null && (
                <span
                  className={`ml-1 ${tone(metrics.llorente_c2, -0.02)}`}
                  title="Llorente et al. (2002) 120d C2: >0 high-vol continuation, <0 mean-reversion/hedging"
                >
                  (C2 {fmtSigned(metrics.llorente_c2, 2, '')})
                </span>
              )}
            </dd>
          </dl>
        </div>
      </div>

      {/* Deterministic Gate Flags + Detail Link */}
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
        {f && (
          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
            {(
              [
                ['HR', f.hr],
                ['DV', f.dv],
                ['LTV', f.ltv],
                ['MF', f.mf],
                ['AC', f.ac],
                ['CS', f.cs],
                ['BR', f.br],
                ['PP', f.pp],
                ...(f.sb !== undefined ? ([['SB', f.sb]] as const) : []),
              ] as const
            ).map(([lbl, ok]) => (
              <span
                key={lbl}
                className={`rounded px-1.5 py-0.5 font-semibold ${
                  ok
                    ? 'bg-emerald-100 text-emerald-800'
                    : 'bg-slate-200/80 text-slate-500'
                }`}
              >
                {lbl}:{ok ? '1' : '0'}
              </span>
            ))}
          </div>
        )}
        <Link
          to={`/stock/${encodeURIComponent(symbol)}`}
          className="font-mono text-xs font-semibold text-slate-700 underline hover:text-amber-700"
        >
          6m chart &amp; signals →
        </Link>
      </div>
    </div>
  )
}
