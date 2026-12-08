/** 同一实物还要按加工约定分行；老单缺少冻结身份时保留原行。 */
interface TubeTerms {
  powder_stock_key?: string | null
  factory_id?: string
  expected_return_date?: string | null
  price_unit?: string
  unit_price?: string | null
  unit_area_sqm?: string | null
}

function decimal(value?: string | null) {
  return value == null || value === '' ? null : Number(value)
}

export function groupPowderLines<T>(rows: T[], terms: (row: T) => TubeTerms, source?: (row: T) => string): T[][] {
  const groups = new Map<string, T[]>()
  rows.forEach((row, index) => {
    const t = terms(row)
    const key = t.powder_stock_key ? JSON.stringify([t.powder_stock_key, t.factory_id, t.expected_return_date,
      t.price_unit, decimal(t.unit_price), t.price_unit === 'SQUARE_METER' ? decimal(t.unit_area_sqm) : null,
      source?.(row)]) : 'line-' + index
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(row)
  })
  return [...groups.values()]
}

/** 最大余数法，包含分批和超收；相同尾数按原明细顺序。 */
export function allocateTubeQuantity(total: number, weights: number[]): number[] {
  const sum = weights.reduce((n, v) => n + v, 0)
  if (!sum) return weights.map((_, i) => i === 0 ? total : 0)
  const shares = weights.map(value => total * value / sum)
  const counts = shares.map(Math.floor)
  const remaining = total - counts.reduce((n, v) => n + v, 0)
  const order = shares.map((v, i) => ({ i, remainder: v - counts[i] })).sort((a, b) => b.remainder - a.remainder)
  order.slice(0, remaining).forEach(({ i }) => { counts[i]++ })
  return counts
}
