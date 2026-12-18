import { useEffect, useState } from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { AppShell } from './components/AppShell/AppShell'
import { LeagueProvider } from './state/LeagueContext'
import { fetchManifest, type Manifest } from './lib/manifest'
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
  // The real manifest now (#130) — /lineup (#128) and /waiver (#129) already fetched it
  // independently of this provider, which is why their rendered week could legitimately differ
  // from what the switcher above them showed while this was still fixture-fed. Loading/error
  // states mirror Lineup.tsx/Waiver.tsx's own pattern for the same fetch.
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
