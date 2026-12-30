import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Sparkles } from 'lucide-react'
import { fetchPicks, fmtDateTimeIST, refreshPicks } from '../api'
import { AccumulationWatchlistPanel } from '../components/AccumulationWatchlistPanel'
import { ActiveBuysPanel } from '../components/ActiveBuysPanel'
import {
  type CapCategoryFilter,
  filterByCap,
  normCapCategory,
} from '../components/CapBadge'
import { MyHoldingsPanel } from '../components/MyHoldingsPanel'
import { PickCard } from '../components/PickCard'
import { RegimeBanner } from '../components/RegimeBanner'
import { WeeklyAccumulationPanel } from '../components/WeeklyAccumulationPanel'
import type { PicksResponse } from '../types'

const CAP_TABS: { key: CapCategoryFilter; label: string }[] = [
  { key: 'ALL', label: 'All (Top 400)' },
  { key: 'LARGE', label: 'Large (1–100)' },
  { key: 'MID', label: 'Mid (101–250)' },
  { key: 'SMALL', label: 'Small (251–400)' },
]

export function PicksPage() {
  const qc = useQueryClient()
  const [capFilter, setCapFilter] = useState<CapCategoryFilter>('ALL')
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['picks'],
    queryFn: fetchPicks,
    staleTime: 5 * 60 * 1000,
  })
  const refresh = useMutation({
    mutationFn: refreshPicks,
    onSuccess: (resp: PicksResponse) => qc.setQueryData(['picks'], resp),
  })

  const topPicks = data?.picks ?? []
  const accumWatchlist = data?.accumulation_watchlist ?? null
  const weeklyAccum = data?.weekly_accumulation ?? null
  const rawActiveBuys = accumWatchlist?.active_buys ?? []
  const filteredActiveBuys = filterByCap(rawActiveBuys, capFilter)

  const filteredWatchlist = accumWatchlist
    ? {
        ...accumWatchlist,
        active: filterByCap(accumWatchlist.active ?? [], capFilter),
        recent_drops: filterByCap(accumWatchlist.recent_drops ?? [], capFilter),
      }
    : null

  const filteredWeekly = weeklyAccum
    ? {
        ...weeklyAccum,
        active_buys: filterByCap(weeklyAccum.active_buys ?? [], capFilter),
        watch: filterByCap(weeklyAccum.watch ?? [], capFilter),
        recent_exits: filterByCap(weeklyAccum.recent_exits ?? [], capFilter),
      }
    : null

  const allBuyRows = [
    ...rawActiveBuys,
    ...(weeklyAccum?.active_buys ?? []),
  ]
  const tabBuyCount = (key: CapCategoryFilter) =>
    key === 'ALL'
      ? allBuyRows.length
      : allBuyRows.filter((r) => normCapCategory(r.cap_category) === key).length

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-slate-900">
            <Sparkles className="h-5 w-5 text-amber-500" />
            Stockiya · Volume Accumulation
          </h1>
          <p className="mt-1 font-mono text-xs text-slate-500">
            Top 400 NSE (by Market Cap) · EOD{' '}
            <span className="font-semibold text-slate-700">{data?.date ?? '—'}</span>
            {data?.generated_at && (
              <span className="ml-2 text-slate-400">
                · updated {fmtDateTimeIST(data.generated_at)}
              </span>
            )}
            {data?.demo_mode && (
              <span className="ml-2 rounded bg-rose-200 px-2 py-0.5 text-[11px] font-bold uppercase text-rose-900">
                DEMO DATA
              </span>
            )}
          </p>
        </div>

        <button
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending || isLoading}
          className="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-sm transition hover:border-slate-400 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            className={`h-4 w-4 ${refresh.isPending ? 'animate-spin' : ''}`}
          />
          {refresh.isPending ? 'Refreshing EOD…' : 'Refresh'}
        </button>
      </header>

      {/* Market Regime Banner (GREEN / RED MARKET) */}
      <RegimeBanner regime={data?.regime} />

      {/* Market-Cap Category Filter (Large 1–100 / Mid 101–250 / Small 251–400) */}
      {data && accumWatchlist && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Category:
          </span>
          {CAP_TABS.map((t) => {
            const active = capFilter === t.key
            const cnt = tabBuyCount(t.key)
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setCapFilter(t.key)}
                className={`rounded-full px-3 py-1 font-mono text-xs font-semibold transition ${
                  active
                    ? 'bg-slate-900 text-white shadow-sm'
                    : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                {t.label}
                {cnt > 0 && (
                  <span
                    className={`ml-1.5 rounded-full px-1.5 py-0.2 text-[10px] ${
                      active ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {cnt}
                  </span>
                )}
              </button>
            )
          })}
        </div>
      )}

      <main className="mt-6">
        {isLoading && <SkeletonTable />}

        {isError && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
            <div className="font-semibold">Could not load picks.</div>
            <div className="mt-1 font-mono text-xs">{(error as Error).message}</div>
          </div>
        )}

        {/* Watchlist-First Persistent Mode (default): BUYs first, Watchlist collapsed below */}
        {data && filteredWatchlist && (
          <>
            <ActiveBuysPanel
              activeBuys={filteredActiveBuys}
              safeBandPct={filteredWatchlist.safe_entry_band_pct ?? 5}
              maxHoldDays={filteredWatchlist.max_hold_days ?? 250}
              replayedDates={filteredWatchlist.replayed_dates ?? []}
            />
            {filteredWeekly && <WeeklyAccumulationPanel weekly={filteredWeekly} />}
            <AccumulationWatchlistPanel watchlist={filteredWatchlist} />
          </>
        )}

        {/* Legacy daily fallback (only when STOCKYA_ACCUM_WATCHLIST=0) */}
        {data && !accumWatchlist && (
          <section>
            {topPicks.length > 0 ? (
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
                {topPicks.map((p) => (
                  <PickCard key={p.symbol} pick={p} />
                ))}
              </div>
            ) : (
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 font-mono text-xs text-slate-600">
                {data.message || '0 picks today.'}
              </div>
            )}
          </section>
        )}

        {/* User's invested holdings — always at the very bottom (config/my_holdings.txt) */}
        {data && <MyHoldingsPanel holdings={data.my_holdings ?? []} />}
      </main>
    </div>
  )
}

function SkeletonTable() {
  return (
    <div className="space-y-4">
      <div className="h-44 animate-pulse rounded-2xl border border-slate-200 bg-white p-6" />
      <div className="h-64 animate-pulse rounded-2xl border border-slate-200 bg-white p-6" />
    </div>
  )
}
