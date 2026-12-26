import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Sparkles } from 'lucide-react'
import { fetchPicks, fmtDateTimeIST, refreshPicks } from '../api'
import { AccumulationWatchlistPanel } from '../components/AccumulationWatchlistPanel'
import { ActiveBuysPanel } from '../components/ActiveBuysPanel'
import { MyHoldingsPanel } from '../components/MyHoldingsPanel'
import { PickCard } from '../components/PickCard'
import { RegimeBanner } from '../components/RegimeBanner'
import { WeeklyAccumulationPanel } from '../components/WeeklyAccumulationPanel'
import type { PicksResponse } from '../types'

export function PicksPage() {
  const qc = useQueryClient()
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
  const activeBuys = accumWatchlist?.active_buys ?? []

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-slate-900">
            <Sparkles className="h-5 w-5 text-amber-500" />
            Stockiya · Volume Accumulation
          </h1>
          <p className="mt-1 font-mono text-xs text-slate-500">
            EOD <span className="font-semibold text-slate-700">{data?.date ?? '—'}</span>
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

      <main className="mt-7">
        {isLoading && <SkeletonTable />}

        {isError && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
            <div className="font-semibold">Could not load picks.</div>
            <div className="mt-1 font-mono text-xs">{(error as Error).message}</div>
          </div>
        )}

        {/* Watchlist-First Persistent Mode (default): BUYs first, Watchlist collapsed below */}
        {data && accumWatchlist && (
          <>
            <ActiveBuysPanel
              activeBuys={activeBuys}
              safeBandPct={accumWatchlist.safe_entry_band_pct ?? 5}
              maxHoldDays={accumWatchlist.max_hold_days ?? 250}
              replayedDates={accumWatchlist.replayed_dates ?? []}
            />
            {weeklyAccum && <WeeklyAccumulationPanel weekly={weeklyAccum} />}
            <AccumulationWatchlistPanel watchlist={accumWatchlist} />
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
