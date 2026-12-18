import { ToolGrid } from '../components/ToolCard/ToolGrid'
import { toolsInSection, type NavSection } from '../lib/navigation'
import { useCurrentWeek } from '../lib/useCurrentWeek'
import { useLeague } from '../state/LeagueContext'
import { TOOLS } from './registry'

/** One section's page: heading, one sentence, grid of its tool cards. */
export function Hub({ section }: { section: NavSection }) {
  const { leagueKey } = useLeague()
  const week = useCurrentWeek(leagueKey)
  return (
    <div>
      <h1>{section.label}</h1>
      <p>{section.blurb}</p>
      <ToolGrid tools={toolsInSection(TOOLS, section.id)} week={week} />
    </div>
  )
}
