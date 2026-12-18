import { weekLabel, type NavTool } from '../../lib/navigation'
import { ToolCard } from './ToolCard'
import styles from './ToolGrid.module.css'

/** A hub's grid of cards; a section with no pages yet says so instead of rendering nothing. */
export function ToolGrid({ tools, week }: { tools: NavTool[]; week: number | null }) {
  if (tools.length === 0) return <p className={styles.empty}>Nothing here yet.</p>
  return (
    <div className={styles.grid}>
      {tools.map((tool) => (
        <ToolCard key={tool.path} tool={tool} week={weekLabel(tool, week)} />
      ))}
    </div>
  )
}
