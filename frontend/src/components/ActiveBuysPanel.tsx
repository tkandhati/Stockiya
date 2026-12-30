import { Fragment, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, TrendingUp } from 'lucide-react'
import { fmtINR } from '../api'
import type { PersistentActiveBuyRow } from '../types'
import { CapBadge, CapGroupRow, groupByCapCategory } from './CapBadge'
import { TechnicalMetricsDrawer } from './TechnicalMetricsDrawer'

/**
 * Persistent Active BUY Board (3-month to 1-year positional framing).
 *
 * Promoted BUY stocks stay live across months (up to 250 sessions / 1y):
 *   - SAFE ENTRY (<= +5% vs trigger)
 *   - MISSED EARLY ENTRY (> +5% vs trigger — wait for pullback)
 *   - FLOW INTACT vs WEAKENING / STAGE-4 EXIT ALERT
 *
 * Click any row to expand deterministic technical metrics (no AI prose).
 */
export function ActiveBuysPanel({
  activeBuys,
  safeBandPct = 5,
  maxHoldDays = 250,
  replayedDates = [],
}: {
  activeBuys: PersistentActiveBuyRow[]
  safeBandPct?: number
  maxHoldDays?: number
  replayedDates?: string[]
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  const toggle = (sym: string) =>
    setExpanded((prev) => ({ ...prev, [sym]: !prev[sym] }))

  const safeCount = activeBuys.filter((b) => b.entry_status === 'safe_entry').length
  const missedCount = activeBuys.filter((b) => b.entry_status === 'missed_early_entry').length
  const reviewCount = activeBuys.filter((b) => b.entry_status === 'review').length
  const staleCount = activeBuys.filter((b) => b.entry_status === 'stale').length

  if (activeBuys.length === 0) {
    return (
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/80 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="h-4 w-1 flex-shrink-0 rounded-full bg-emerald-500" />
          <TrendingUp className="h-4 w-4 text-emerald-600" />
          <h2 className="text-sm font-bold text-slate-900">
            Daily Active BUYs (0)
          </h2>
          <span className="font-mono text-xs text-slate-500">
            · Confirmed Strong-Base breakouts appear here &amp; persist up to 1y ({maxHoldDays}d)
          </span>
        </div>
        {replayedDates.length > 0 && (
          <span
            className="rounded-full bg-sky-100 px-2.5 py-0.5 font-mono text-xs font-semibold text-sky-800"
            title={`Replayed EOD dates: ${replayedDates.join(', ')}`}
          >
            +{replayedDates.length}d replayed
          </span>
        )}
      </section>
    )
  }

  return (
    <section>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="mt-1 h-5 w-1 flex-shrink-0 rounded-full bg-emerald-500" />
          <div>
            <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
              <TrendingUp className="h-4 w-4 text-emerald-600" />
              Daily Active BUYs ({activeBuys.length})
            </h2>
            <p className="mt-0.5 font-mono text-xs text-slate-500">
              Persistent up to 1y ({maxHoldDays}d) · Safe band &le; +{safeBandPct}% · 3m–1y milestones +25% / +50% · Stage-4 exit alerts · Click row for metrics
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs font-semibold">
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {safeCount} safe entry
          </span>
          {missedCount > 0 && (
            <span className="rounded-full bg-amber-100 px-2.5 py-1 text-amber-800">
              {missedCount} missed early
            </span>
          )}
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
          {replayedDates.length > 0 && (
            <span
              className="rounded-full bg-sky-100 px-2.5 py-1 text-sky-800"
              title={`Replayed EOD dates: ${replayedDates.join(', ')}`}
            >
              +{replayedDates.length}d replayed
            </span>
          )}
        </div>
      </div>

      <div className="mt-4 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Stock</th>
                <th className="px-3 py-3 text-center">Entry Status</th>
                <th className="px-3 py-3 text-center">Flow</th>
                <th className="px-3 py-3 text-right">Promoted</th>
                <th className="px-3 py-3 text-right">Trigger → Now</th>
                <th className="px-3 py-3 text-right">Base Floor</th>
                <th className="px-3 py-3 text-right">+25% / +50%</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(() => {
                const groups = groupByCapCategory(activeBuys)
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
                      const isOpen = !!expanded[row.symbol]
                      const isSafe = row.entry_status === 'safe_entry'
                      const isWarn = row.flow_status === 'selling_warning'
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
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-slate-600">
                                  {row.trigger_kind === 'pocket_pivot' ? 'PP' : 'BR'}
                                </span>
                              </div>
                              {(row.sector || (row.company && row.company !== row.symbol)) && (
                                <div className="ml-5 max-w-[200px] truncate text-xs text-slate-500">
                                  {row.sector ? `${row.sector}` : row.company}
                                </div>
                              )}
                            </td>

                      <td className="px-3 py-3 text-center">
                        {row.entry_status === 'safe_entry' ? (
                          <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-emerald-800">
                            SAFE ENTRY
                          </span>
                        ) : row.entry_status === 'review' ? (
                          <span
                            className="rounded-full bg-rose-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-rose-800"
                            title="Below safe band or warning active — wait for fresh confirmation"
                          >
                            REVIEW
                          </span>
                        ) : row.entry_status === 'stale' ? (
                          <span
                            className="rounded-full bg-slate-200 px-2.5 py-0.5 font-mono text-[11px] font-bold text-slate-700"
                            title="Missing fresh EOD data on latest scan — status unconfirmed"
                          >
                            STALE
                          </span>
                        ) : (
                          <span className="rounded-full bg-amber-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-amber-900">
                            MISSED EARLY
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-center">
                        {(() => {
                          const e2 = row.weekly_exit_alert
                          if (e2?.tier === 'exit_alert') {
                            return (
                              <span
                                className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2 py-0.5 font-mono text-[11px] font-bold text-white"
                                title={`Weekly Stage-4 (${e2.week_ending ?? '—'}): ${e2.reason_label} — review for exit next session`}
                              >
                                <AlertTriangle className="h-3 w-3" />
                                EXIT ALERT
                              </span>
                            )
                          }
                          if (e2?.tier === 'weakening') {
                            return (
                              <span
                                className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-bold text-amber-900"
                                title={`Weekly Stage-4 (${e2.week_ending ?? '—'}): ${e2.reason_label} — hold & review`}
                              >
                                <AlertTriangle className="h-3 w-3" />
                                WEAKENING
                              </span>
                            )
                          }
                          if (isWarn) {
                            return (
                              <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 font-mono text-[11px] font-bold text-rose-800">
                                <AlertTriangle className="h-3 w-3" />
                                SELL WARN
                              </span>
                            )
                          }
                          return (
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-700">
                              INTACT
                            </span>
                          )
                        })()}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div className="font-semibold">{row.promoted_date.slice(5)}</div>
                        <div className="text-[11px] text-slate-400">
                          +{row.days_since_promotion}d · w{row.days_watched}d
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className="text-slate-800">
                          {fmtINR(row.trigger_price)} →{' '}
                          <span className="font-semibold">{fmtINR(row.current_price)}</span>
                        </div>
                        <div
                          className={`text-[11px] font-semibold ${
                            row.pct_from_trigger >= 0
                              ? 'text-emerald-700'
                              : 'text-rose-600'
                          }`}
                        >
                          {row.pct_from_trigger >= 0 ? '+' : ''}
                          {row.pct_from_trigger.toFixed(1)}%
                          {row.safe_entry_max != null && isSafe && (
                            <span className="ml-1 font-normal text-slate-400">
                              (max {fmtINR(row.safe_entry_max)})
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs text-slate-700">
                        <div className="font-semibold">{fmtINR(row.support_floor)}</div>
                        {row.invalidation_floor != null && (
                          <div className="text-[11px] text-rose-600">
                            fail &lt; {fmtINR(row.invalidation_floor)}
                          </div>
                        )}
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
    </section>
  )
}
