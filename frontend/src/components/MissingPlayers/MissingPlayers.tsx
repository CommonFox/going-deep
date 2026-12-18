import { StatusBadge } from '../StatusBadge/StatusBadge'

export type MissingPlayer = {
  player_name: string | null
  position: string
  injury_status?: string | null
  injury_status_source?: string | null
}

/** The bench players nobody projected this week, each with the injury label that usually explains
 * the blank. */
export function MissingPlayers({ rows }: { rows: MissingPlayer[] }) {
  return (
    <>
      {rows.map((row, index) => (
        <span key={`${row.player_name}-${index}`}>
          {index > 0 ? ', ' : ''}
          {row.player_name} ({row.position}){' '}
          <StatusBadge status={row.injury_status} source={row.injury_status_source} />
        </span>
      ))}
    </>
  )
}
