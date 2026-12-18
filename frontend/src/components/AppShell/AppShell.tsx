import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { BackLink } from '../BackLink/BackLink'
import { activeSection } from '../../lib/navigation'
import { SECTIONS, TOOLS } from '../../routes/registry'
import { FreshnessBanner } from '../FreshnessBanner/FreshnessBanner'
import { useLeague } from '../../state/LeagueContext'
import { platformLabel } from '../../lib/platform'
import styles from './AppShell.module.css'

/** Nav, freshness banner, and the platform toggle — wraps every route so none of them re-derive
 * this state per page the way the Streamlit app did. #180 replaced the old combined league/week
 * dropdown with this toggle once it turned out no route read the week axis at all. */
export function AppShell() {
  const { leagueKeys, leagueKey, setLeagueKey } = useLeague()
  const active = activeSection(SECTIONS, TOOLS, useLocation().pathname)

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <nav className={styles.nav}>
          <NavLink to="/" className={styles.brand}>
            going deep
          </NavLink>
          {SECTIONS.map((section) => (
            <NavLink
              key={section.id}
              to={section.path}
              className={`${styles.link} ${section.id === active ? styles.active : ''}`}
            >
              {section.label}
            </NavLink>
          ))}
        </nav>
        <div className={`mono ${styles.toggle}`} role="group" aria-label="Platform">
          {leagueKeys.map((key) => (
            <button
              key={key}
              type="button"
              className={styles.toggleButton}
              aria-pressed={key === leagueKey}
              onClick={() => setLeagueKey(key)}
            >
              {platformLabel(key)}
            </button>
          ))}
        </div>
      </header>
      <div className={styles.bannerSlot}>
        <FreshnessBanner />
      </div>
      <main className={styles.main}>
        <BackLink />
        <Outlet />
      </main>
    </div>
  )
}
