import { useLeague } from '../state/LeagueContext'
import { currentWeekFor } from './manifest'

/** The current week for a league from the manifest, or null when it names none — cards just omit
 * the week then, since a hub is navigation and shouldn't fail on a missing entry. */
export function useCurrentWeek(leagueKey: string): number | null {
  const { manifest } = useLeague()
  return currentWeekFor(manifest, leagueKey)?.week ?? null
}
