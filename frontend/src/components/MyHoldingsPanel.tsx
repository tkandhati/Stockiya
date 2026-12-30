import { Fragment, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Plus,
  X,
} from 'lucide-react'
import { addHolding, fmtINR, removeHolding } from '../api'
import type { MyHoldingRow, PicksResponse } from '../types'
import { CapBadge, CapGroupRow, groupByCapCategory } from './CapBadge'
import { TechnicalMetricsDrawer } from './TechnicalMetricsDrawer'

function fmtSigned(v: number | null | undefined, digits = 1, suffix = '%'): string {
  if (v == null || Number.isNaN(v)) return '—'
  return `${v >= 0 ? '+' : ''}${v.toFixed(digits)}${suffix}`
}

function tone(v: number | null | undefined, goodMin = 0): string {
  if (v == null || Number.isNaN(v)) return 'text-slate-500'
  return v >= goodMin ? 'text-emerald-700' : 'text-rose-600'
}

function boardBadge(status: string): { label: string; cls: string } | null {
  switch (status) {
    case 'both_buys':
      return { label: 'BOTH BUYs', cls: 'bg-emerald-600 text-white' }
    case 'daily_buy':
      return { label: 'DAILY BUY', cls: 'bg-emerald-100 text-emerald-800' }
    case 'weekly_buy':
      return { label: 'WEEKLY BUY', cls: 'bg-indigo-100 text-indigo-800' }
    case 'watchlist_armed':
      return { label: 'ARMED', cls: 'bg-amber-100 text-amber-900' }
    case 'watchlist_building':
      return { label: 'WATCH', cls: 'bg-slate-100 text-slate-700' }
    case 'weekly_watch':
      return { label: 'WK WATCH', cls: 'bg-indigo-50 text-indigo-700' }
    default:
      return null
  }
}

/**
 * My Invested Holdings — always rendered at the very bottom of the Stockiya page.
 *
 * Backed by `config/my_holdings.txt` and evaluated inside the SAME single
 * pipeline run (no extra universe scans). Inline + Add / × edits the config
 * file and updates only that single symbol on the cached response.
 */
export function MyHoldingsPanel({ holdings }: { holdings: MyHoldingRow[] }) {
  const qc = useQueryClient()
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [inputSym, setInputSym] = useState('')
  const [formErr, setFormErr] = useState<string | null>(null)

  const toggle = (sym: string) =>
    setExpanded((prev) => ({ ...prev, [sym]: !prev[sym] }))

  const addMut = useMutation({
    mutationFn: (sym: string) => addHolding(sym),
    onSuccess: (resp) => {
      setInputSym('')
      setFormErr(null)
      qc.setQueryData<PicksResponse>(['picks'], (old) =>
        old ? { ...old, my_holdings: resp.my_holdings } : old,
      )
    },
    onError: (err: Error) => {
      setFormErr(err.message)
    },
  })

  const delMut = useMutation({
    mutationFn: (sym: string) => removeHolding(sym),
    onSuccess: (resp) => {
      setFormErr(null)
      qc.setQueryData<PicksResponse>(['picks'], (old) =>
        old ? { ...old, my_holdings: resp.my_holdings } : old,
      )
    },
    onError: (err: Error) => {
      setFormErr(err.message)
    },
  })

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault()
    const cleaned = inputSym.trim()
    if (!cleaned || addMut.isPending) return
    setFormErr(null)
    addMut.mutate(cleaned)
  }

  const exitCount = holdings.filter((h) => h.weekly_alert?.tier === 'exit_alert').length
  const weakCount = holdings.filter((h) => h.weekly_alert?.tier === 'weakening').length
  const intactCount = holdings.filter(
    (h) => h.data_status === 'ok' && h.weekly_alert?.tier === 'intact',
  ).length

  return (
    <section className="mt-8 border-t border-slate-200 pt-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="mt-1 h-5 w-1 flex-shrink-0 rounded-full bg-indigo-500" />
          <div>
            <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
              <Briefcase className="h-4 w-4 text-indigo-600" />
              My Invested Holdings ({holdings.length})
            </h2>
            <p className="mt-0.5 font-mono text-xs text-slate-500">
              Always checked in the same run · config/my_holdings.txt · Daily flow &amp; Weekly Stage-4 exit health · Click row for metrics
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {intactCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 font-mono text-xs font-semibold text-emerald-800">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {intactCount} intact
            </span>
          )}
          {weakCount > 0 && (
            <span className="rounded-full bg-amber-100 px-2.5 py-1 font-mono text-xs font-semibold text-amber-900">
              {weakCount} weakening
            </span>
          )}
          {exitCount > 0 && (
            <span className="rounded-full bg-rose-600 px-2.5 py-1 font-mono text-xs font-semibold text-white">
              {exitCount} exit alert
            </span>
          )}

          <form onSubmit={handleAdd} className="flex items-center gap-1.5">
            <input
              type="text"
              value={inputSym}
              onChange={(e) => setInputSym(e.target.value.toUpperCase())}
              placeholder="Add NSE ticker…"
              aria-label="Add NSE ticker to My Invested Holdings"
              disabled={addMut.isPending}
              className="w-36 rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-mono text-xs text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={addMut.isPending || !inputSym.trim()}
              className="inline-flex items-center gap-1 rounded-lg border border-indigo-600 bg-indigo-600 px-2.5 py-1 font-mono text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              {addMut.isPending ? 'Adding…' : 'Add'}
            </button>
          </form>
        </div>
      </div>

      {formErr && (
        <div className="mt-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 font-mono text-xs text-rose-700">
          {formErr}
        </div>
      )}

      {holdings.length === 0 ? (
        <div className="mt-3 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-4 font-mono text-xs text-slate-500">
          No invested holdings configured yet. Add an NSE symbol above or edit{' '}
          <span className="font-semibold text-slate-700">config/my_holdings.txt</span>.
        </div>
      ) : (
        <div className="mt-4 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3 text-left">Stock</th>
                <th className="px-3 py-3 text-center">Stage-4 Alert</th>
                <th className="px-3 py-3 text-center">Daily Flow</th>
                <th className="px-3 py-3 text-right">Price (1d / 30d)</th>
                <th className="px-3 py-3 text-right">vs 50d / 150d MA</th>
                <th className="px-3 py-3 text-right">Floors (20d / 60d)</th>
                <th className="px-3 py-3 text-right">OBV-90 · CMF · Deliv</th>
                <th className="w-10 px-2 py-3 text-center" aria-label="Remove" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(() => {
                const groups = groupByCapCategory(holdings)
                const showHeaders = groups.length > 1
                return groups.map((grp) => (
                  <Fragment key={grp.category}>
                    {showHeaders && (
                      <CapGroupRow
                        category={grp.category}
                        colSpan={8}
                        count={grp.rows.length}
                      />
                    )}
                    {grp.rows.map((row) => {
                      const symClean = row.symbol.replace(/\.NS$/i, '')
                      const isOpen = !!expanded[row.symbol]
                      const badge = boardBadge(row.board_status)
                      const wkAlert = row.weekly_alert
                      const wm = row.weekly_metrics
                      const isRemoving = delMut.isPending && delMut.variables === row.symbol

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
                                {!row.in_universe && (
                                  <span
                                    className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-slate-500"
                                    title="Outside Top-400 scan universe — tracked via config/my_holdings.txt"
                                  >
                                    EXT
                                  </span>
                                )}
                                {badge && (
                                  <span
                                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase ${badge.cls}`}
                                  >
                                    {badge.label}
                                  </span>
                                )}
                              </div>
                              {(row.sector || (row.company && row.company !== row.symbol)) && (
                                <div className="ml-5 max-w-[200px] truncate text-xs text-slate-500">
                                  {row.sector ? row.sector : row.company}
                                </div>
                              )}
                            </td>

                      <td className="px-3 py-3 text-center">
                        {row.data_status === 'pending_refresh' ? (
                          <span
                            className="rounded-full bg-sky-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-sky-800"
                            title={row.status_note ?? 'Click Refresh to fetch NSE bhavcopy history'}
                          >
                            PENDING
                          </span>
                        ) : row.data_status === 'no_data' ? (
                          <span
                            className="rounded-full bg-slate-200 px-2.5 py-0.5 font-mono text-[11px] font-bold text-slate-700"
                            title={row.status_note ?? 'No OHLCV data available'}
                          >
                            NO DATA
                          </span>
                        ) : row.data_status === 'short_history' ? (
                          <span
                            className="rounded-full bg-slate-200 px-2.5 py-0.5 font-mono text-[11px] font-bold text-slate-700"
                            title={row.status_note ?? 'Fewer than 200 trading bars'}
                          >
                            SHORT HIST
                          </span>
                        ) : row.stale ? (
                          <span
                            className="rounded-full bg-slate-200 px-2.5 py-0.5 font-mono text-[11px] font-bold text-slate-700"
                            title={row.status_note ?? 'Bar lags latest universe EOD'}
                          >
                            STALE
                          </span>
                        ) : wkAlert?.tier === 'exit_alert' ? (
                          <span
                            className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2 py-0.5 font-mono text-[11px] font-bold text-white"
                            title={`Weekly Stage-4 (${wkAlert.week_ending ?? '—'}): ${wkAlert.reason_label}`}
                          >
                            <AlertTriangle className="h-3 w-3" />
                            EXIT ALERT
                          </span>
                        ) : wkAlert?.tier === 'weakening' ? (
                          <span
                            className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-bold text-amber-900"
                            title={`Weekly Stage-4 (${wkAlert.week_ending ?? '—'}): ${wkAlert.reason_label}`}
                          >
                            <AlertTriangle className="h-3 w-3" />
                            WEAKENING
                          </span>
                        ) : (
                          <span
                            className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-mono text-[11px] font-bold text-emerald-800"
                            title={
                              wkAlert?.week_ending
                                ? `Weekly Stage-4 intact (wk ${wkAlert.week_ending})`
                                : 'Structure intact'
                            }
                          >
                            INTACT
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-center">
                        {row.flow_status === 'selling_warning' ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 font-mono text-[11px] font-bold text-rose-800">
                            <AlertTriangle className="h-3 w-3" />
                            SELL WARN
                          </span>
                        ) : row.flow_status === 'intact' ? (
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-700">
                            INTACT
                          </span>
                        ) : (
                          <span className="font-mono text-xs text-slate-400">—</span>
                        )}
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className="font-semibold text-slate-800">
                          {row.current_price != null ? fmtINR(row.current_price) : '—'}
                        </div>
                        <div className="text-[11px]">
                          <span className={tone(row.day_change_pct, 0)}>
                            {fmtSigned(row.day_change_pct, 1)}
                          </span>
                          <span className="mx-1 text-slate-300">·</span>
                          <span className={tone(row.ret_30d_pct, 0)}>
                            30d {fmtSigned(row.ret_30d_pct, 1)}
                          </span>
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className={tone(row.vs_ma50_pct, 0)}>
                          50d {fmtSigned(row.vs_ma50_pct, 1)}
                        </div>
                        <div className={`text-[11px] ${tone(row.vs_ma150_pct, 0)}`}>
                          150d {fmtSigned(row.vs_ma150_pct, 1)}
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div className="text-slate-800">
                          {row.support_20d != null ? fmtINR(row.support_20d) : '—'} /{' '}
                          {row.base60_floor != null ? fmtINR(row.base60_floor) : '—'}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {row.pos_52w_pct != null
                            ? `52w ${row.pos_52w_pct.toFixed(0)}%`
                            : row.bar_date ?? '—'}
                        </div>
                      </td>

                      <td className="px-3 py-3 text-right font-mono text-xs">
                        <div>
                          <span className={tone(row.obv_90d, 0)}>
                            {fmtSigned(row.obv_90d, 1)}
                          </span>
                          <span className="mx-1 text-slate-300">·</span>
                          <span className={tone(row.cmf_21d, 0)}>
                            {fmtSigned(row.cmf_21d, 2, '')}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {row.delivery_pct != null
                            ? `Deliv ${row.delivery_pct.toFixed(0)}%`
                            : 'Deliv —'}
                          {row.rs_60d != null && (
                            <span className={`ml-1.5 ${tone(row.rs_60d, 0)}`}>
                              RS {fmtSigned(row.rs_60d, 0)}
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-2 py-3 text-center">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            if (!delMut.isPending) delMut.mutate(row.symbol)
                          }}
                          disabled={isRemoving}
                          aria-label={`Remove ${symClean} from My Invested Holdings`}
                          title={`Remove ${symClean} from config/my_holdings.txt`}
                          className="rounded p-1 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>

                    {isOpen && (
                      <tr>
                        <td colSpan={8} className="p-0">
                          {row.status_note && (
                            <div className="border-b border-slate-200 bg-amber-50/80 px-4 py-2 font-mono text-xs text-amber-900">
                              {row.status_note}
                            </div>
                          )}
                          {wm && (
                            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-indigo-50/50 px-4 py-2 font-mono text-[11px] text-slate-700">
                              <span className="font-semibold text-indigo-900">
                                Weekly ({wkAlert?.week_ending ?? '—'}):{' '}
                                {wkAlert?.reason_label ?? 'Intact'}
                              </span>
                              <div className="flex flex-wrap items-center gap-3">
                                <span>
                                  30w MA:{' '}
                                  <strong className={tone(wm.vs_ma30_pct, 0)}>
                                    {wm.ma30 != null ? fmtINR(wm.ma30) : '—'} (
                                    {fmtSigned(wm.vs_ma30_pct, 1)})
                                  </strong>
                                </span>
                                <span>
                                  10w MA:{' '}
                                  <strong className={tone(wm.vs_ma10_pct, 0)}>
                                    {fmtSigned(wm.vs_ma10_pct, 1)}
                                  </strong>
                                </span>
                                <span>
                                  OBV-20w:{' '}
                                  <strong className={tone(wm.obv_20w, 0)}>
                                    {fmtSigned(wm.obv_20w, 1)}
                                  </strong>
                                </span>
                                <span>
                                  CMF-10w:{' '}
                                  <strong className={tone(wm.cmf_10w, 0)}>
                                    {fmtSigned(wm.cmf_10w, 3, '')}
                                  </strong>
                                </span>
                                <span>
                                  Dist(6w): <strong>{wm.dist_weeks_6w ?? 0}</strong>
                                </span>
                              </div>
                            </div>
                          )}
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
      )}
    </section>
  )
}
