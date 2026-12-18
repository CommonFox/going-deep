/** Cases for the section-hub navigation in `navigation.ts`, enumerated before it was written.
 * Source: the section-hub structure borrowed from thefantasyfootballadvice.com (four sections, each
 * a page of tool cards, one registry feeding nav + hubs + home + back links).
 *
 * Grouping (`toolsInSection`, `groupBySection`):
 * 1. A section's tools come back in registry order, and only that section's.
 * 2. A tool with no section (Kitchen Sink) appears in no section's list and no group.
 * 3. A section with no tools yet (Rest of season, Stats) still appears in `groupBySection`, with
 *    an empty list — the nav and Home show every section before its pages exist.
 *
 * Active section (`activeSection`):
 * 4. A hub's own path activates that section.
 * 5. A tool's path activates the tool's section — Lineup lights up "My league".
 * 6. A trailing slash and a nested path under a tool (`/lineup/x`) resolve like the bare path.
 * 7. Home (`/`), an unsectioned tool (`/kitchen-sink`) and an unknown path activate nothing.
 * 8. `/stats-extra` does not match `/stats`: matching is on whole path segments, not prefixes.
 *
 * Back link (`backLinkFor`):
 * 9. A sectioned tool's page links back to its hub, labelled with the section.
 * 10. A hub, Home, an unsectioned tool and an unknown path get no back link.
 * 10b. A tool registered beneath its hub's path (`/this-week/streamers`) still links back to that
 *     hub, and still lights that hub in the nav.
 *
 * Card week (`weekLabel`):
 * 11. A weekly tool with a known week reads "Week 15"; a non-weekly tool reads nothing; a weekly
 *     tool with no week known (manifest naming no week for the league) reads nothing, never
 *     "Week undefined".
 *
 * Registry integrity (the real `TOOLS`/`SECTIONS`):
 * 12. Every tool path and hub path is unique, and no tool path collides with a hub path.
 * 13. Every sectioned tool names a section that exists.
 * 14. The four sections are, in order, My league, This week, Rest of season, Stats; the paths the
 *     app already shipped (/lineup, /waiver, /viewing-guide, /weekly-rankings, /kitchen-sink) are
 *     still registered, with Lineup, Waiver and Viewing guide under My league, Weekly rankings
 *     under This week, and Kitchen Sink under no section.
 */
import { describe, expect, it } from 'vitest'
import {
  activeSection,
  backLinkFor,
  groupBySection,
  toolsInSection,
  weekLabel,
  type NavSection,
  type NavTool,
} from './navigation'
import { SECTIONS, TOOLS } from '../routes/registry'

const sections: NavSection[] = [
  { id: 'mine', label: 'My league', path: '/my-league', blurb: 'a' },
  { id: 'week', label: 'This week', path: '/this-week', blurb: 'b' },
  { id: 'empty', label: 'Stats', path: '/stats', blurb: 'c' },
]
const tools: NavTool[] = [
  { path: '/lineup', title: 'Lineup', description: 'x', section: 'mine', weekly: true },
  { path: '/rankings', title: 'Rankings', description: 'y', section: 'week', weekly: true },
  { path: '/waiver', title: 'Waiver', description: 'z', section: 'mine', weekly: false },
  { path: '/kitchen-sink', title: 'Kitchen Sink', description: 'k', section: null, weekly: false },
]

describe('grouping', () => {
  it('1: keeps registry order within a section and excludes other sections', () => {
    expect(toolsInSection(tools, 'mine').map((t) => t.path)).toEqual(['/lineup', '/waiver'])
  })
  it('2: leaves unsectioned tools out of every group', () => {
    const all = groupBySection(sections, tools).flatMap((g) => g.tools.map((t) => t.path))
    expect(all).not.toContain('/kitchen-sink')
  })
  it('3: keeps an empty section as an empty group', () => {
    const groups = groupBySection(sections, tools)
    expect(groups.map((g) => g.section.id)).toEqual(['mine', 'week', 'empty'])
    expect(groups[2].tools).toEqual([])
  })
})

describe('activeSection', () => {
  it('4: hub path activates its section', () => {
    expect(activeSection(sections, tools, '/this-week')).toBe('week')
  })
  it('5: tool path activates the tool section', () => {
    expect(activeSection(sections, tools, '/lineup')).toBe('mine')
  })
  it('6: tolerates trailing slash and nested paths', () => {
    expect(activeSection(sections, tools, '/lineup/')).toBe('mine')
    expect(activeSection(sections, tools, '/lineup/x')).toBe('mine')
  })
  it('7: home, unsectioned and unknown paths activate nothing', () => {
    expect(activeSection(sections, tools, '/')).toBeNull()
    expect(activeSection(sections, tools, '/kitchen-sink')).toBeNull()
    expect(activeSection(sections, tools, '/nope')).toBeNull()
  })
  it('8: matches whole segments only', () => {
    expect(activeSection(sections, tools, '/stats-extra')).toBeNull()
  })
})

describe('backLinkFor', () => {
  it('9: tool page links to its hub', () => {
    expect(backLinkFor(sections, tools, '/waiver')).toEqual({ to: '/my-league', label: 'My league' })
  })
  it('10: no back link on hubs, home, unsectioned or unknown paths', () => {
    for (const path of ['/my-league', '/', '/kitchen-sink', '/nope']) {
      expect(backLinkFor(sections, tools, path)).toBeNull()
    }
  })
})

describe('tools nested under a hub path', () => {
  const nested: NavTool[] = [
    ...tools,
    { path: '/this-week/streamers', title: 'Streamers', description: 's', section: 'week', weekly: true },
  ]
  it('10b: links back to the hub and activates it', () => {
    expect(backLinkFor(sections, nested, '/this-week/streamers')).toEqual({ to: '/this-week', label: 'This week' })
    expect(activeSection(sections, nested, '/this-week/streamers')).toBe('week')
  })
})

describe('weekLabel', () => {
  it('11: only weekly tools with a known week get a label', () => {
    expect(weekLabel(tools[0], 15)).toBe('Week 15')
    expect(weekLabel(tools[2], 15)).toBeNull()
    expect(weekLabel(tools[0], null)).toBeNull()
  })
})

describe('real registry', () => {
  it('12: paths are unique across tools and hubs', () => {
    const paths = [...SECTIONS.map((s) => s.path), ...TOOLS.map((t) => t.path)]
    expect(new Set(paths).size).toBe(paths.length)
  })
  it('13: every sectioned tool names an existing section', () => {
    const ids = new Set(SECTIONS.map((s) => s.id))
    for (const tool of TOOLS) if (tool.section !== null) expect(ids.has(tool.section)).toBe(true)
  })
  it('14: four sections in order and the shipped pages keep their paths', () => {
    expect(SECTIONS.map((s) => s.label)).toEqual(['My league', 'This week', 'Rest of season', 'Stats'])
    const byPath = new Map(TOOLS.map((t) => [t.path, t.section]))
    const label = (path: string) => SECTIONS.find((s) => s.id === byPath.get(path))?.label
    expect(label('/lineup')).toBe('My league')
    expect(label('/waiver')).toBe('My league')
    expect(label('/viewing-guide')).toBe('My league')
    expect(label('/weekly-rankings')).toBe('This week')
    expect(byPath.has('/kitchen-sink')).toBe(true)
    expect(byPath.get('/kitchen-sink')).toBeNull()
  })
})
