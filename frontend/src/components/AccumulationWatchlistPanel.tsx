import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  ShieldAlert,
  XCircle,
} from 'lucide-react'
import { fmtINR } from '../api'
import type { AccumulationWatchlistSnapshot } from '../types'
import { CapBadge, CapGroupRow, groupByCapCategory } from './CapBadge'
import { TechnicalMetricsDrawer } from './TechnicalMetricsDrawer'

/**
 * Stateful Early-Accumulation Watchlist (Qualify -> Track -> Drop -> Promote).
 * Clean numeric top-level view; click any row to inspect technical metrics.
 */
export function AccumulationWatchlistPanel({
  watchlist,
}: {
  watchlist: AccumulationWatchlistSnapshot
}) {
  const [showTable, setShowTable] = useState(false)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [showDrops, setShowDrops] = useState(false)

  const toggle = (sym: string) =>
    setExpanded((prev) => ({ ...prev, [sym]: !prev[sym] }))

  const active = watchlist.active ?? []
  const drops = watchlist.recent_drops ?? []
  const stats = watchlist.stats
  const minDays = watchlist.min_watch_days ?? 10

  return (
    <section className="mt-10 border-t border-slate-200 pt-7">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-slate-50/70 px-4 py-3.5">
        <button
          type="button"
          onClick={() => setShowTable((v) => !v)}
          className="flex items-start gap-3 text-left"
        >
          <span className="mt-1 h-5 w-1 flex-shrink-0 rounded-full bg-amber-500" />
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Eye className="h-4 w-4 text-amber-600" />
              Daily Accumulation Watchlist ({stats.active_total})
              <span className="rounded-md border border-slate-300 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-600">
                {showTable ? 'Hide ▾' : 'Show ▸'}
              </span>
            </h2>
            <p className="mt-0.5 font-mono text-xs text-slate-500">
              Upcoming bases (not BUYs yet) · Min {minDays}d before BUY · 60d base &le; 28% · MA50&gt;MA150
            </p>
          </div>
        </button>

        {/* Numeric summary pills */}
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs font-semibold">
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {stats.armed_for_breakout} armed (&ge;{minDays}d)
          </span>
          <span className="rounded-full bg-slate-200/80 px-2.5 py-1 text-slate-700">
            {stats.building_base} building
          </span>
          {stats.added_today > 0 && (
            <span className="rounded-full bg-sky-100 px-2.5 py-1 text-sky-800">
              +{stats.added_today} added
            </span>
          )}
          {drops.length > 0 && (
            <button
              type="button"
              onClick={() => setShowDrops((v) => !v)}
              className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-800 transition hover:bg-rose-100"
            >
              <XCircle className="h-3.5 w-3.5" />
              {stats.dropped_today > 0
                ? `${stats.dropped_today} dropped/failed`
                : `${drops.length} recent drops`}
              <span className="ml-0.5 opacity-70">{showDrops ? '▾' : '▸'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Active watchlist table (collapsed by default so BUYs stay front and center) */}
      {showTable && (active.length > 0 ? (
        <div className="mt-4 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Stock</th>
                <th className="px-3 py-3 text-center">Stage</th>
                <th className="px-3 py-3 text-right">Watched</th>
                <th className="px-3 py-3 text-right">Price</th>
                <th className="px-3 py-3 text-right">Pivot (20d)</th>
                <th className="px-3 py-3 text-right">Base Floor</th>
                <th className="px-3 py-3 text-right">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(() => {
                const groups = groupByCapCategory(active)
                const showHeaders = groups.length > 1
                return groups.map((grp) => (
                  <Fragment key={grp.category}>
                    {showHeaders && (
                      <CapGroupRow
                        category={grp.category}
                        colSpan={7}
                        count={grp.rows.length}
                      />
                    )}
                    {grp.rows.map((row) => {
                      const symClean = row.symbol.replace(/\.NS$/i, '')
                      const dist = row.distance_to_pivot_pct
                      const nearPivot = dist != null && dist >= -3.0
                      const isOpen = !!expanded[row.symbol]
                      return (
                        <Fragment key={row.symbol}>
                          <tr
                            onClick={() => toggle(row.symbol)}
                            className="cursor-pointer transition hover:bg-slate-50"
                          >
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {isOpen ? (
                                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                                ) : (
                                  <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                                )}
                                <span className="font-semibold text-slate-900">
                                  {symClean}
                                </span>
                                <CapBadge
                                  category={row.cap_category}
                                  rank={row.mcap_rank}
                                />
                              </div>
                              {(row.sector || (row.company && row.company !== row.symbol)) && (
                                <div className="ml-5 max-w-[200px] truncate text-xs text-slate-500">
                                  {row.sector ? row.sector : row.company}
                                </div>
                              )}
                            </td>

                      <td className="px-3 py-3 text-center">
                        {row.armed ? (
                          <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-mono text-[11px] font-bold text-emerald-800">
                            ARMED
                          </span>
                        ) : (
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-600">
                            BUILDING
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div className="font-semibold">{row.days_watched}d</div>
                        <div className="text-[11px] text-slate-400">
                          {row.added_date.slice(5)}
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-800">
                        <div className="font-semibold">
                          {row.current_price != null ? fmtINR(row.current_price) : '—'}
                        </div>
                        {row.since_added_pct != null && (
                          <div
                            className={`text-[11px] ${
                              row.since_added_pct >= 0
                                ? 'text-emerald-700'
                                : 'text-rose-600'
                            }`}
                          >
                            {row.since_added_pct >= 0 ? '+' : ''}
                            {row.since_added_pct.toFixed(1)}%
                          </div>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className="text-slate-800">
                          {row.pivot_high != null ? fmtINR(row.pivot_high) : '—'}
                        </div>
                        {dist != null && (
                          <div
                            className={`text-[11px] font-semibold ${
                              nearPivot ? 'text-emerald-700' : 'text-slate-500'
                            }`}
                          >
                            {dist >= 0 ? '+' : ''}
                            {dist.toFixed(1)}%
                          </div>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div>{fmtINR(row.support_floor)}</div>
                        {(row.range_20d_pct != null || row.base60_depth_pct != null) && (
                          <div className="text-[11px] text-slate-400">
                            {row.range_20d_pct != null ? `20d ${row.range_20d_pct.toFixed(0)}%` : ''}
                            {row.range_20d_pct != null && row.base60_depth_pct != null ? ' · ' : ''}
                            {row.base60_depth_pct != null ? `60d ${row.base60_depth_pct.toFixed(0)}%` : ''}
                          </div>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs font-bold text-slate-900">
                        {row.watch_score != null ? row.watch_score.toFixed(0) : '—'}
                      </td>
                    </tr>

                    {isOpen && (
                      <tr>
                        <td colSpan={7} className="p-0">
                          <TechnicalMetricsDrawer
                            symbol={row.symbol}
                            metrics={row.metrics}
                          />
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
        <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 font-mono text-xs text-slate-600">
          0 early bases currently on Watchlist.
        </div>
      ))}

      {/* Dropped / Failed BUY audit strip */}
      {showDrops && drops.length > 0 && (
        <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50/50 p-4">
          <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-wide text-rose-800">
            <ShieldAlert className="h-4 w-4" />
            Dropped / Failed ({drops.length})
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {drops.map((d) => {
              const symClean = d.symbol.replace(/\.NS$/i, '')
              const isBuyFail = d.source === 'active_buy'
              return (
                <Link
                  key={`${d.symbol}-${d.dropped_date}-${d.reason}`}
                  to={`/stock/${encodeURIComponent(d.symbol)}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs text-slate-800 shadow-sm hover:border-rose-300"
                  title={`${d.added_date ?? '—'} -> ${d.dropped_date} (${d.days_watched}d)`}
                >
                  <span
                    className={`rounded px-1 py-0.5 font-mono text-[10px] font-bold ${
                      isBuyFail
                        ? 'bg-rose-600 text-white'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {isBuyFail ? 'BUY FAIL' : 'DROP'}
                  </span>
                  <span className="font-semibold">{symClean}</span>
                  <span className="text-rose-700">{d.reason_label}</span>
                  <span className="font-mono text-[11px] text-slate-400">
                    {d.dropped_date.slice(5)} · {d.days_watched}d
                    {d.change_pct != null
                      ? ` · ${d.change_pct >= 0 ? '+' : ''}${d.change_pct.toFixed(1)}%`
                      : ''}
                  </span>
                </Link>
              )
            })}
          </div>
        </div>
      )}
    </section>
  )
}
