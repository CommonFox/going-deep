import { Link } from 'react-router-dom'
import { ToolGrid } from '../components/ToolCard/ToolGrid'
import { groupBySection } from '../lib/navigation'
import { useCurrentWeek } from '../lib/useCurrentWeek'
import { useLeague } from '../state/LeagueContext'
import { SECTIONS, TOOLS } from './registry'
import styles from './Home.module.css'

/** Every section's cards, so any page is two clicks from here. */
export function Home() {
  const { leagueKey } = useLeague()
  const week = useCurrentWeek(leagueKey)
  return (
    <div>
      <h1>going deep</h1>
      <p>Fantasy football tools for both leagues.</p>
      {groupBySection(SECTIONS, TOOLS).map(({ section, tools }) => (
        <section key={section.id} className={styles.section}>
          <h2>
            <Link to={section.path} className={styles.sectionLink}>
              {section.label}
            </Link>
          </h2>
          <ToolGrid tools={tools} week={week} />
        </section>
      ))}
    </div>
  )
}
