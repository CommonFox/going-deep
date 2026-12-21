/** Intent: "Show a status badge on Lineup" — a bench player with no projection is usually Out or
 * IR, so the caption that names him carries the label that explains the blank. */
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { MissingPlayers } from './MissingPlayers'

describe('MissingPlayers', () => {
  it('shows the injury label beside a player with no projection, and none beside a healthy one', () => {
    const html = renderToStaticMarkup(
      <MissingPlayers
        rows={[
          { player_name: 'Hurt Back', position: 'RB', injury_status: 'IR', injury_status_source: 'sleeper' },
          { player_name: 'Plain Wideout', position: 'WR' },
        ]}
      />,
    )
    expect(html).toContain('Hurt Back (RB)')
    expect(html).toContain('>IR<')
    expect(html).toContain('IR (source: sleeper)')
    expect(html).toContain('Plain Wideout (WR)')
    expect(html.match(/<span class/g)).toHaveLength(1)
  })
})
