export type CapCategoryFilter = 'ALL' | 'LARGE' | 'MID' | 'SMALL'

const CAT_ORD: Record<string, number> = {
  LARGE: 1,
  MID: 2,
  SMALL: 3,
  OTHER: 4,
}

export function normCapCategory(cat?: string | null): string {
  const c = (cat ?? '').trim().toUpperCase()
  return c === 'LARGE' || c === 'MID' || c === 'SMALL' ? c : 'OTHER'
}

export function sortByCategoryAndStock<
  T extends { symbol: string; cap_category?: string | null; mcap_rank?: number | null },
>(rows: T[]): T[] {
  return [...rows].sort((a, b) => {
    const ca = CAT_ORD[normCapCategory(a.cap_category)] ?? 99
    const cb = CAT_ORD[normCapCategory(b.cap_category)] ?? 99
    if (ca !== cb) return ca - cb
    const ra = a.mcap_rank ?? 999999
    const rb = b.mcap_rank ?? 999999
    if (ra !== rb) return ra - rb
    return a.symbol.localeCompare(b.symbol)
  })
}

export function filterByCap<T extends { cap_category?: string | null }>(
  rows: T[],
  filter: CapCategoryFilter,
): T[] {
  if (filter === 'ALL') return rows
  return rows.filter((r) => normCapCategory(r.cap_category) === filter)
}

export function groupByCapCategory<
  T extends { symbol: string; cap_category?: string | null; mcap_rank?: number | null },
>(rows: T[]): { category: string; rows: T[] }[] {
  const ordered = sortByCategoryAndStock(rows)
  const groups: { category: string; rows: T[] }[] = []
  for (const row of ordered) {
    const cat = normCapCategory(row.cap_category)
    const last = groups[groups.length - 1]
    if (last && last.category === cat) {
      last.rows.push(row)
    } else {
      groups.push({ category: cat, rows: [row] })
    }
  }
  return groups
}

export function capGroupHeading(category: string): string {
  switch (normCapCategory(category)) {
    case 'LARGE':
      return 'Large Cap (1–100)'
    case 'MID':
      return 'Mid Cap (101–250)'
    case 'SMALL':
      return 'Small Cap (251–400)'
    default:
      return 'Other'
  }
}

export function CapBadge({
  category,
  rank,
}: {
  category?: string | null
  rank?: number | null
}) {
  if (!category && rank == null) return null
  const cat = normCapCategory(category)
  const cls =
    cat === 'LARGE'
      ? 'bg-slate-800 text-white'
      : cat === 'MID'
        ? 'bg-sky-100 text-sky-900'
        : cat === 'SMALL'
          ? 'bg-amber-100 text-amber-900'
          : 'bg-slate-100 text-slate-600'
  const label = cat === 'OTHER' ? 'CAP' : cat
  return (
    <span
      className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase ${cls}`}
      title={
        rank != null
          ? `${capGroupHeading(cat)} · Market-cap rank #${rank}`
          : capGroupHeading(cat)
      }
    >
      {label}
      {rank != null ? ` #${rank}` : ''}
    </span>
  )
}

export function CapGroupRow({
  category,
  colSpan,
  count,
}: {
  category: string
  colSpan: number
  count: number
}) {
  return (
    <tr className="bg-slate-100/80">
      <td
        colSpan={colSpan}
        className="px-4 py-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-slate-600"
      >
        {capGroupHeading(category)}{' '}
        <span className="font-normal text-slate-400">({count})</span>
      </td>
    </tr>
  )
}
