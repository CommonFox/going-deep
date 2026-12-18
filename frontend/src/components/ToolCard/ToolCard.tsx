import { Link } from 'react-router-dom'
import type { NavTool } from '../../lib/navigation'
import styles from './ToolCard.module.css'

export function ToolCard({ tool, week }: { tool: NavTool; week: string | null }) {
  return (
    <Link to={tool.path} className={styles.card}>
      <span className={styles.title}>{tool.title}</span>
      <span className={styles.description}>{tool.description}</span>
      {week && <span className={`mono ${styles.week}`}>{week}</span>}
    </Link>
  )
}
