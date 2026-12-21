import styles from '../../lib/waiverColumns.module.css'
import { isUnavailable } from '../../lib/injuryStatus'

/** An injury label beside a player's name, in the same pill the Waiver page's "on waivers" tag
 * uses; Out and IR-type labels take the site's existing "bad" red. Renders nothing for no status,
 * so a healthy player carries no mark. */
export function StatusBadge({ status, source }: { status: string | null | undefined; source?: string | null }) {
  if (!status) return null
  return (
    <span
      className={`${styles.badge} ${isUnavailable(status) ? styles.unavailable : ''}`}
      title={source ? `${status} (source: ${source})` : status}
    >
      {status}
    </span>
  )
}
