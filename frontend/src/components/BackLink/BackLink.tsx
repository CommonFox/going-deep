import { Link, useLocation } from 'react-router-dom'
import { backLinkFor } from '../../lib/navigation'
import { SECTIONS, TOOLS } from '../../routes/registry'
import styles from './BackLink.module.css'

/** Mounted once by AppShell so no tool page repeats it; renders nothing off a tool page. */
export function BackLink() {
  const { pathname } = useLocation()
  const back = backLinkFor(SECTIONS, TOOLS, pathname)
  if (!back) return null
  return (
    <Link to={back.to} className={styles.back}>
      ← {back.label}
    </Link>
  )
}
