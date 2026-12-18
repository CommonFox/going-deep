import type { ReactNode } from 'react'
import { useLeague } from '../../state/LeagueContext'
import { unpublishedMessage } from '../../lib/manifest'
import { EmptyState } from '../EmptyState/EmptyState'

/** Shows `children`, or says the page has not been published yet when the build the app read
 * never held `table` — a page shipped ahead of the next data publish is not an error or a blank. */
export function PublishedGate({ table, title, children }: { table?: string; title: string; children: ReactNode }) {
  const { manifest } = useLeague()
  const message = table ? unpublishedMessage(manifest, table, title) : null
  return message ? <EmptyState message={message} /> : <>{children}</>
}
