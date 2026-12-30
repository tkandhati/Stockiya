import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ShieldAlert,
} from 'lucide-react'
import { fmtINR } from '../api'
import type {
  WeeklyAccumulationSnapshot,
  WeeklyMetrics,
} from '../types'
import { CapBadge, CapGroupRow, groupByCapCategory } from './CapBadge'

function fmtSigned(v: number | null | undefined, digits = 1, suffix = '%'): string {
  if (v == null || Number.isNaN(v)) return '—'
  return `${v >= 0 ? '+' : ''}${v.toFixed(digits)}${suffix}`
}

function tone(v: number | null | undefined, goodMin = 0): string {
  if (v == null) return 'text-slate-600'
  return v >= goodMin ? 'text-emerald-700' : 'text-rose-600'
}

function WeeklyMetricsDrawer({
  symbol,
  metrics,
}: {
  symbol: string
  metrics?: WeeklyMetrics | null
}) {
  if (!metrics) {
    return (
      <div className="flex items-center justify-between bg-slate-50 px-4 py-3 text-xs text-slate-500">
        <span>No weekly metrics cached yet.</span>
        <Link
          to={`/stock/${encodeURIComponent(symbol)}`}
          className="font-mono font-semibold text-slate-700 underline"
        >
          6m chart →
        </Link>
      </div>
    )
  }

  return (
    <div className="bg-slate-50/90 px-4 py-3.5 text-xs">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {/* Weekly Structure */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Weekly Structure (10w / 30w)
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">10w MA (vs / slp)</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.vs_ma10_pct, 0)}>
                {fmtSigned(metrics.vs_ma10_pct, 1)}
              </span>{' '}
              /{' '}
              <span className={tone(metrics.ma10_slope_pct, 0)}>
                {fmtSigned(metrics.ma10_slope_pct, 1)}
              </span>
            </dd>
            <dt className="text-slate-500">30w MA (vs / slp)</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.vs_ma30_pct, 0)}>
                {fmtSigned(metrics.vs_ma30_pct, 1)}
              </span>{' '}
              /{' '}
              <span className={tone(metrics.ma30_slope_pct, 0)}>
                {fmtSigned(metrics.ma30_slope_pct, 1)}
              </span>
            </dd>
            <dt className="text-slate-500">13w Ceil / 52w Off</dt>
            <dd className="text-right text-slate-800">
              {metrics.hi13w_prev != null ? fmtINR(metrics.hi13w_prev) : '—'}{' '}
              ({fmtSigned(metrics.off_hi52w_pct ?? metrics.off_hi13w_pct, 1)})
            </dd>
            <dt className="text-slate-500">12w Base (dp / HL)</dt>
            <dd className="text-right text-slate-800">
              {metrics.base12_depth_pct != null ? `${metrics.base12_depth_pct.toFixed(1)}%` : '—'} /{' '}
              <span className={metrics.higher_low_12w ? 'font-semibold text-emerald-700' : 'text-slate-500'}>
                {metrics.higher_low_12w === true ? 'HL:1' : metrics.higher_low_12w === false ? 'HL:0' : '—'}
              </span>
            </dd>
            <dt className="text-slate-500">4w Rng (%ile / xATR)</dt>
            <dd className="text-right text-slate-800">
              {metrics.rng4w_pctile != null ? `P${metrics.rng4w_pctile.toFixed(0)}` : '—'} /{' '}
              {metrics.rng4w_over_watr != null ? `${metrics.rng4w_over_watr.toFixed(2)}x` : '—'}
            </dd>
            <dt className="text-slate-500">&ge;30w (8w) / Turn</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.wks_above_ma30_8, 6)}>
                {metrics.wks_above_ma30_8 != null ? `${metrics.wks_above_ma30_8}/8` : '—'}
              </span>{' '}
              /{' '}
              {metrics.med_turn_cr != null ? `₹${metrics.med_turn_cr.toFixed(0)}Cr` : '—'}
            </dd>
          </dl>
        </div>

        {/* Self-Excluding Volume & Delivery */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Weekly Volume &amp; Delivery
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">Vol vs 10w Med</dt>
            <dd className="text-right text-slate-800">
              {metrics.vol_ratio_med10 != null ? `${metrics.vol_ratio_med10.toFixed(2)}x` : '—'}
            </dd>
            <dt className="text-slate-500">Vol 52w %ile</dt>
            <dd className={`text-right font-semibold ${tone(metrics.vol_pctile52, 70)}`}>
              {metrics.vol_pctile52 != null ? `P${metrics.vol_pctile52.toFixed(0)}` : '—'}
            </dd>
            <dt className="text-slate-500">Close Loc / Wk-PP</dt>
            <dd className="text-right text-slate-800">
              {metrics.w_cloc != null ? metrics.w_cloc.toFixed(2) : '—'} /{' '}
              <span className={metrics.weekly_pp ? 'font-bold text-emerald-700' : 'text-slate-400'}>
                {metrics.weekly_pp ? 'PP:1' : 'PP:0'}
              </span>
            </dd>
            <dt className="text-slate-500">AVWAP-26w (slp)</dt>
            <dd className="text-right text-slate-800">
              {metrics.avwap_26w != null ? fmtINR(metrics.avwap_26w) : '—'}{' '}
              <span className={tone(metrics.avwap_26w_sl, 0)}>
                ({fmtSigned(metrics.avwap_26w_sl, 1)})
              </span>
            </dd>
            <dt className="text-slate-500" title="Volume-weighted Σdeliverable / Σtraded (display-only)">
              Wk Deliv % (med)
            </dt>
            <dd className="text-right text-slate-800">
              {metrics.weekly_delivery_pct != null
                ? `${metrics.weekly_delivery_pct.toFixed(1)}%`
                : '—'}
              {metrics.weekly_delivery_prior_med != null && (
                <span className="ml-1 text-slate-400">
                  ({metrics.weekly_delivery_prior_med.toFixed(0)}%)
                </span>
              )}
            </dd>
          </dl>
        </div>

        {/* Multi-Week Flow & Stage-4 Health */}
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-slate-400">
            10w–26w Flow &amp; Stage-4 Health
          </div>
          <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono">
            <dt className="text-slate-500">UD-10w Ratio</dt>
            <dd className={`text-right font-semibold ${tone(metrics.ud_10w, 1.15)}`}>
              {metrics.ud_10w != null ? `${metrics.ud_10w.toFixed(2)}x` : '—'}
            </dd>
            <dt className="text-slate-500">CMF-10w</dt>
            <dd className={`text-right font-semibold ${tone(metrics.cmf_10w, 0)}`}>
              {fmtSigned(metrics.cmf_10w, 3, '')}
            </dd>
            <dt className="text-slate-500">OBV-10w / 20w</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.obv_10w, 0)}>{fmtSigned(metrics.obv_10w, 1)}</span> /{' '}
              <span className={tone(metrics.obv_20w, 0)}>{fmtSigned(metrics.obv_20w, 1)}</span>
            </dd>
            <dt className="text-slate-500">RS-13w / 26w</dt>
            <dd className="text-right text-slate-800">
              <span className={tone(metrics.rs_13w, 0)}>{fmtSigned(metrics.rs_13w, 1)}</span> /{' '}
              <span className={tone(metrics.rs_26w, 0)}>{fmtSigned(metrics.rs_26w, 1)}</span>
            </dd>
            <dt className="text-slate-500">Dist Wks (6w)</dt>
            <dd
              className={`text-right font-semibold ${
                (metrics.dist_weeks_6w ?? 0) >= 2 ? 'text-rose-600' : 'text-emerald-700'
              }`}
            >
              {metrics.dist_weeks_6w ?? 0} / 6
            </dd>
            <dt className="text-slate-500">Detail</dt>
            <dd className="text-right">
              <Link
                to={`/stock/${encodeURIComponent(symbol)}`}
                className="font-semibold text-slate-700 underline hover:text-amber-700"
              >
                6m chart →
              </Link>
            </dd>
          </dl>
        </div>
      </div>
    </div>
  )
}

/**
 * Parallel Weekly Self-Normalized Accumulation Engine + 2-Tier E2 Alert Pilot.
 * Runs alongside live Daily Watchlist without replacing live BUY rules.
 */
export function WeeklyAccumulationPanel({
  weekly,
}: {
  weekly: WeeklyAccumulationSnapshot
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [showWatch, setShowWatch] = useState(false)
  const [showExits, setShowExits] = useState(false)

  const toggle = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }))

  const buys = weekly.active_buys ?? []
  const watch = weekly.watch ?? []
  const exits = weekly.recent_exits ?? []
  const stats = weekly.stats
  const exitTag = weekly.exit_model === 'legacy_e2' ? 'E2' : 'Stage-4'
  const maxWeeks = weekly.max_hold_weeks ?? 52
  const safeBandPct = weekly.safe_entry_band_pct ?? 5
  const safeCount = buys.filter((b) => b.entry_status === 'safe_entry').length
  const reviewCount = buys.filter((b) => b.entry_status === 'review').length
  const staleCount = buys.filter((b) => b.entry_status === 'stale').length

  return (
    <section className="mt-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="mt-1 h-5 w-1 flex-shrink-0 rounded-full bg-indigo-500" />
          <div>
            <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
              <Calendar className="h-4 w-4 text-indigo-600" />
              Weekly Active BUYs ({stats.active_buys_total})
            </h2>
            <p className="mt-0.5 font-mono text-xs text-slate-500">
              Completed wk {weekly.completed_week_ending ?? '—'}
              {weekly.current_week_in_progress ? ' (mid-week partial excluded)' : ''} · 13w breakout · Safe band &le; +{safeBandPct}% · 3m–1y ({maxWeeks}w) · {exitTag} exit alerts · Click row for metrics
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs font-semibold">
          {stats.exit_alert_count > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2.5 py-1 text-white">
              <AlertTriangle className="h-3.5 w-3.5" />
              {stats.exit_alert_count} exit alert
            </span>
          )}
          {stats.weakening_count > 0 && (
            <span className="rounded-full bg-amber-100 px-2.5 py-1 text-amber-900">
              {stats.weakening_count} weakening
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {safeCount} safe entry
          </span>
          {reviewCount > 0 && (
            <span className="rounded-full bg-rose-100 px-2.5 py-1 text-rose-800">
              {reviewCount} review
            </span>
          )}
          {staleCount > 0 && (
            <span className="rounded-full bg-slate-200 px-2.5 py-1 text-slate-700">
              {staleCount} stale
            </span>
          )}
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
            {stats.intact_count} intact
          </span>
          {watch.length > 0 && (
            <button
              type="button"
              onClick={() => setShowWatch((v) => !v)}
              className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-indigo-800 transition hover:bg-indigo-100"
            >
              {watch.length} weekly watchlist {showWatch ? '▾' : '▸'}
            </button>
          )}
          {exits.length > 0 && (
            <button
              type="button"
              onClick={() => setShowExits((v) => !v)}
              className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-800 transition hover:bg-rose-100"
            >
              {exits.length} {exitTag} exits {showExits ? '▾' : '▸'}
            </button>
          )}
        </div>
      </div>

      {/* Weekly Active BUYs Table */}
      {buys.length > 0 ? (
        <div className="mt-4 overflow-x-auto rounded-2xl border border-indigo-200/80 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-indigo-50/50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Stock</th>
                <th className="px-3 py-3 text-center">{exitTag} Alert</th>
                <th className="px-3 py-3 text-center">Entry</th>
                <th className="px-3 py-3 text-right">Wk Fired</th>
                <th className="px-3 py-3 text-right">Trigger → Now</th>
                <th className="px-3 py-3 text-right">4w Floor</th>
                <th className="px-3 py-3 text-right">+25% / +50%</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(() => {
                const groups = groupByCapCategory(buys)
                const showHeaders = groups.length > 1
                return groups.map((grp) => (
                  <Fragment key={`wbg:${grp.category}`}>
                    {showHeaders && (
                      <CapGroupRow
                        category={grp.category}
                        colSpan={7}
                        count={grp.rows.length}
                      />
                    )}
                    {grp.rows.map((row) => {
                      const symClean = row.symbol.replace(/\.NS$/i, '')
                      const k = `wb:${row.symbol}`
                      const isOpen = !!expanded[k]
                      const tier = row.alert?.tier ?? 'intact'
                      return (
                        <Fragment key={k}>
                          <tr
                            onClick={() => toggle(k)}
                            className="cursor-pointer transition hover:bg-slate-50"
                          >
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {isOpen ? (
                                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                                ) : (
                                  <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                                )}
                                <span className="font-semibold text-slate-900">{symClean}</span>
                                <CapBadge
                                  category={row.cap_category}
                                  rank={row.mcap_rank}
                                />
                                {row.metrics?.weekly_pp && (
                                  <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-indigo-800">
                                    W-PP
                                  </span>
                                )}
                              </div>
                              {row.sector && (
                                <div className="ml-5 max-w-[200px] truncate text-xs text-slate-500">
                                  {row.sector}
                                </div>
                              )}
                            </td>

                      <td className="px-3 py-3 text-center">
                        {tier === 'exit_alert' ? (
                          <span
                            className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2.5 py-0.5 font-mono text-[11px] font-bold text-white"
                            title={`${row.alert?.reason_label} — review for exit next tradable session`}
                          >
                            <AlertTriangle className="h-3 w-3" />
                            EXIT ALERT
                          </span>
                        ) : tier === 'weakening' ? (
                          <span
                            className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-amber-900"
                            title={`${row.alert?.reason_label} — hold & review`}
                          >
                            WEAKENING
                          </span>
                        ) : (
                          <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-emerald-800">
                            INTACT
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-center font-mono text-[11px] font-bold">
                        {row.entry_status === 'safe_entry' ? (
                          <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-emerald-800">
                            SAFE ENTRY
                          </span>
                        ) : row.entry_status === 'review' ? (
                          <span
                            className="rounded-full bg-rose-100 px-2.5 py-0.5 text-rose-800"
                            title="Below safe band or alert active — wait for fresh confirmation"
                          >
                            REVIEW
                          </span>
                        ) : row.entry_status === 'stale' ? (
                          <span
                            className="rounded-full bg-slate-200 px-2.5 py-0.5 text-slate-700"
                            title={`No completed bar for wk ${weekly.completed_week_ending ?? '—'} — status unconfirmed`}
                          >
                            STALE
                          </span>
                        ) : (
                          <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-amber-900">
                            MISSED EARLY
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div className="font-semibold">{row.promoted_week.slice(5)}</div>
                        <div className="text-[11px] text-slate-400">+{row.weeks_active}w</div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className="text-slate-800">
                          {fmtINR(row.trigger_price)} →{' '}
                          <span className="font-semibold">{fmtINR(row.current_price)}</span>
                        </div>
                        <div
                          className={`text-[11px] font-semibold ${
                            row.pct_from_trigger >= 0 ? 'text-emerald-700' : 'text-rose-600'
                          }`}
                        >
                          {fmtSigned(row.pct_from_trigger, 1)}
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        {fmtINR(row.support_floor)}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div>
                          {(row.review_zone_25 ?? row.review_zone_20) != null
                            ? fmtINR((row.review_zone_25 ?? row.review_zone_20)!)
                            : '—'}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {(row.review_zone_50 ?? row.review_zone_30) != null
                            ? fmtINR((row.review_zone_50 ?? row.review_zone_30)!)
                            : '—'}
                        </div>
                      </td>
                    </tr>

                    {isOpen && (
                      <tr>
                        <td colSpan={7} className="p-0">
                          <WeeklyMetricsDrawer symbol={row.symbol} metrics={row.metrics} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                      )
                    })}
                  </Fragment>
                ))
              })()}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 font-mono text-xs text-slate-600">
          0 Weekly Active BUYs for completed week {weekly.completed_week_ending ?? '—'}.
        </div>
      )}

      {/* Collapsible Weekly Coiling Watchlist */}
      {showWatch && watch.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5 text-left">Weekly Coil</th>
                <th className="px-3 py-2.5 text-right">Price</th>
                <th className="px-3 py-2.5 text-right">13w Ceiling</th>
                <th className="px-3 py-2.5 text-right">4w Floor</th>
                <th className="px-3 py-2.5 text-right">4w Rng %ile</th>
                <th className="px-3 py-2.5 text-right">UD-10w</th>
                <th className="px-3 py-2.5 text-right">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(() => {
                const groups = groupByCapCategory(watch)
                const showHeaders = groups.length > 1
                return groups.map((grp) => (
                  <Fragment key={`wwg:${grp.category}`}>
                    {showHeaders && (
                      <CapGroupRow
                        category={grp.category}
                        colSpan={7}
                        count={grp.rows.length}
                      />
                    )}
                    {grp.rows.map((row) => {
                      const symClean = row.symbol.replace(/\.NS$/i, '')
                      const k = `ww:${row.symbol}`
                      const isOpen = !!expanded[k]
                      return (
                        <Fragment key={k}>
                          <tr
                            onClick={() => toggle(k)}
                            className="cursor-pointer transition hover:bg-slate-50"
                          >
                            <td className="px-4 py-2.5">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {isOpen ? (
                                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                                ) : (
                                  <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                                )}
                                <span className="font-semibold text-slate-900">{symClean}</span>
                                <CapBadge
                                  category={row.cap_category}
                                  rank={row.mcap_rank}
                                />
                              </div>
                            </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs text-slate-800">
                        {fmtINR(row.current_price)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs">
                        <div>{row.ceiling_13w != null ? fmtINR(row.ceiling_13w) : '—'}</div>
                        <div className="text-[11px] text-slate-500">
                          {fmtSigned(row.off_ceiling_pct, 1)}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs text-slate-700">
                        {row.support_floor != null ? fmtINR(row.support_floor) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs text-emerald-700">
                        {row.rng4w_pctile != null ? `P${row.rng4w_pctile.toFixed(0)}` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs text-emerald-700">
                        {row.ud_10w != null ? `${row.ud_10w.toFixed(2)}x` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-xs font-bold text-slate-900">
                        {row.score != null ? row.score.toFixed(0) : '—'}
                      </td>
                    </tr>
                    {isOpen && (
                      <tr>
                        <td colSpan={7} className="p-0">
                          <WeeklyMetricsDrawer symbol={row.symbol} metrics={row.metrics} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                      )
                    })}
                  </Fragment>
                ))
              })()}
            </tbody>
          </table>
        </div>
      )}

      {/* Collapsible Recent Weekly Exits */}
      {showExits && exits.length > 0 && (
        <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50/50 p-4">
          <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-wide text-rose-800">
            <ShieldAlert className="h-4 w-4" />
            Recent Weekly {exitTag} Exit Alerts ({exits.length})
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {exits.map((ex) => (
              <Link
                key={`${ex.symbol}-${ex.exit_week}`}
                to={`/stock/${encodeURIComponent(ex.symbol)}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-2.5 py-1 font-mono text-xs text-slate-800 shadow-sm hover:border-rose-300"
              >
                <span className="font-bold">{ex.symbol.replace(/\.NS$/i, '')}</span>
                <span className="text-rose-700">{ex.reason_label}</span>
                <span className="text-[11px] text-slate-500">
                  {ex.exit_week.slice(5)} · {ex.weeks_held}w · {fmtSigned(ex.return_pct, 1)}
                </span>
              </Link>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
