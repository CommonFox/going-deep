/** Pure helpers behind the section hubs: the nav, Home, each hub and every tool page's back link
 * all read the same `NavSection`/`NavTool` lists (`routes/registry.tsx`), so a page registers once. */

export interface NavSection {
  id: string
  label: string
  path: string
  /** The one sentence under a hub's heading. */
  blurb: string
}

export interface NavTool {
  path: string
  title: string
  description: string
  /** `null`: routable but listed on no hub and absent from nav (Kitchen Sink). */
  section: string | null
  /** Shows the current week on its card. */
  weekly: boolean
}

export function toolsInSection<T extends NavTool>(tools: T[], sectionId: string): T[] {
  return tools.filter((tool) => tool.section === sectionId)
}

export function groupBySection<T extends NavTool>(sections: NavSection[], tools: T[]) {
  return sections.map((section) => ({ section, tools: toolsInSection(tools, section.id) }))
}

function normalize(pathname: string): string {
  return pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
}

function matchesPath(pathname: string, base: string): boolean {
  return pathname === base || pathname.startsWith(`${base}/`)
}

export function activeSection(sections: NavSection[], tools: NavTool[], pathname: string): string | null {
  const path = normalize(pathname)
  const hub = sections.find((section) => matchesPath(path, section.path))
  if (hub) return hub.id
  const tool = tools.find((candidate) => matchesPath(path, candidate.path))
  return tool?.section ?? null
}

export function backLinkFor(
  sections: NavSection[],
  tools: NavTool[],
  pathname: string,
): { to: string; label: string } | null {
  const path = normalize(pathname)
  if (sections.some((section) => matchesPath(path, section.path))) return null
  const tool = tools.find((candidate) => matchesPath(path, candidate.path))
  const section = sections.find((candidate) => candidate.id === tool?.section)
  return section ? { to: section.path, label: section.label } : null
}

export function weekLabel(tool: NavTool, week: number | null): string | null {
  return tool.weekly && week !== null ? `Week ${week}` : null
}
