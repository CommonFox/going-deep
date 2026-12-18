import { useEffect, useState } from 'react'
import { fetchCurrentWeek } from './currentWeek'

/** The current week for a league, or null while loading or when none is published — cards just
 * omit the week then, since a hub is navigation and shouldn't fail on a missing file. */
export function useCurrentWeek(leagueKey: string): number | null {
  const [week, setWeek] = useState<number | null>(null)
  useEffect(() => {
    let cancelled = false
    fetchCurrentWeek()
      .then((entries) => {
        if (!cancelled) setWeek(entries.find((entry) => entry.league_key === leagueKey)?.week ?? null)
      })
      .catch(() => {
        if (!cancelled) setWeek(null)
      })
    return () => {
      cancelled = true
    }
  }, [leagueKey])
  return week
}
