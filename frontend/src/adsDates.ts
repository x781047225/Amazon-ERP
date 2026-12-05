// Relative ranges use report-account calendars, not the operator's browser day.
// With multiple zones, stop at the latest day completed in every selected account.
export const adsToday = (at = new Date(), timeZone = 'UTC') => new Intl.DateTimeFormat('sv-SE', {
  timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
}).format(at)
export function adsPeriodDates(value: string, at = new Date(), zones: string | string[] = 'UTC'): string[] {
  const selected = typeof zones === 'string' ? [zones] : zones
  const today = (selected.length ? selected : ['UTC']).map(zone => adsToday(at, zone)).sort()[0]!
  const end = new Date(today + 'T12:00:00Z')
  if (value !== 'today' && value !== 'custom') end.setUTCDate(end.getUTCDate() - 1)
  const start = new Date(end)
  if (['3', '7', '14', '30'].includes(value)) start.setUTCDate(start.getUTCDate() - Number(value) + 1)
  else if (['m3', 'm6', 'y1'].includes(value)) {
    const day = start.getUTCDate()
    start.setUTCDate(1)
    start.setUTCMonth(start.getUTCMonth() - (value === 'm3' ? 3 : value === 'm6' ? 6 : 12))
    const last = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0)).getUTCDate()
    start.setUTCDate(Math.min(day, last) + 1)
  }
  return [start, end].map(d => d.toISOString().slice(0, 10))
}
