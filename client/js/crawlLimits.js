export function defaultCrawlLimits(saved = {}) {
  const defaults = { max_seconds: 600, max_total_bytes: 20000000, frontier_cap: 200, fetch_delay_ms: 0, parallel_fetch: 2, preview_pages: 3 }
  return Object.fromEntries(Object.entries(defaults).map(([key, value]) => [key, saved[key] ?? value]))
}

// Подсказки для нового плана. Выбранные вручную границы имеют приоритет.
export function autoBudget(pages) {
  const count = Math.min(10000, Math.max(1, Number(pages) || 50))
  return {
    max_seconds: Math.min(43200, Math.max(600, count * 5)),
    max_total_bytes: Math.min(1000000000, Math.max(20000000, count * 200000)),
    frontier_cap: Math.max(200, count * 2),
  }
}

export function autoBudgetPayload(pages, overrides) {
  const budget = autoBudget(pages)
  for (const key of Object.keys(budget)) {
    const saved = overrides?.[key]
    if (saved != null && saved !== '') budget[key] = Number(saved)
  }
  return budget
}
