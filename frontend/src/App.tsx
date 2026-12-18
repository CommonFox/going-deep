import { useEffect, useState } from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { AppShell } from './components/AppShell/AppShell'
import { LeagueProvider } from './state/LeagueContext'
import { fetchManifest, type Manifest } from './lib/manifest'
import { setGenerationExpiredHandler } from './lib/exportFetch'
import { LoadingState } from './components/LoadingState/LoadingState'
import { ErrorState } from './components/ErrorState/ErrorState'
import { PublishedGate } from './components/PublishedGate/PublishedGate'
import { Home } from './routes/Home'
import { Hub } from './routes/Hub'
import { SECTIONS, TOOLS } from './routes/registry'

type ManifestState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; manifest: Manifest }

export function App() {
  // The one manifest read: every page takes its generation, current week and file list from this
  // copy through LeagueProvider, so a page never sees files of two builds.
  const [state, setState] = useState<ManifestState>({ status: 'loading' })
  const [retryToken, setRetryToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    fetchManifest()
      .then((manifest) => {
        if (!cancelled) setState({ status: 'ready', manifest })
      })
      .catch((error) => {
        if (!cancelled) {
          setState({ status: 'error', message: error instanceof Error ? error.message : String(error) })
        }
      })
    return () => {
      cancelled = true
    }
  }, [retryToken])

  // A page asked for a file of a generation that two newer publishes have since deleted. Re-read
  // the whole manifest: a newer generation replaces it for every page at once, so no page mixes
  // snapshots, and each page's own effect reloads from it. The same generation means nothing
  // newer exists, and the page's error stays.
  const currentGeneration = state.status === 'ready' ? state.manifest.generation : null
  useEffect(() => {
    if (currentGeneration === null) return
    let refreshing = false
    setGenerationExpiredHandler(() => {
      if (refreshing) return
      refreshing = true
      fetchManifest()
        .then((manifest) => {
          if (manifest.generation !== currentGeneration) setState({ status: 'ready', manifest })
        })
        .catch(() => {})
        .finally(() => {
          refreshing = false
        })
    })
    return () => setGenerationExpiredHandler(null)
  }, [currentGeneration])

  if (state.status === 'loading') return <LoadingState label="Loading…" />
  if (state.status === 'error') {
    return <ErrorState message={state.message} onRetry={() => setRetryToken((token) => token + 1)} />
  }

  return (
    <LeagueProvider manifest={state.manifest}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<Home />} />
            {SECTIONS.map((section) => (
              <Route key={section.id} path={section.path} element={<Hub section={section} />} />
            ))}
            {TOOLS.map((tool) => (
              <Route
                key={tool.path}
                path={tool.path}
                element={
                  <PublishedGate table={tool.table} title={tool.title}>
                    <tool.component />
                  </PublishedGate>
                }
              />
            ))}
          </Route>
        </Routes>
      </BrowserRouter>
    </LeagueProvider>
  )
}
