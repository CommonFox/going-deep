# frontend

The React SPA for `going-deep` (#111) — reads JSON exported by `src/export/` and is otherwise a
static site. No app backend, no database; the one exception is `api/data.ts` (#130), a small
Vercel Function that proxies reads from the private Blob store production data lives in — see the
root `README.md`'s "Front end" section for the full rebuild → export → publish → deploy loop.

```bash
npm install
npm run dev     # http://localhost:5173, data/export/ served straight off disk (vite.config.ts)
npm run build   # type-checks then builds to dist/
npm run lint    # oxlint
npm run test    # vitest
```

`/kitchen-sink` (routable, not in the nav) renders every design-system primitive in every state (loading, empty, error,
stale) against fixture data — the place to eyeball a theme or component change. See #127.

`/lineup` is the real lineup optimizer (#128). `/waiver` is the real waiver board (#129).
`/weekly-rankings` ranks every player projected this week, with a game strip and a compare rail.
`/stat-projections` shows each player's projected passing, rushing and receiving line for the week.
`/ros-rankings` ranks every QB/RB/WR/TE on rest-of-season value over replacement (`trade_value`), with ROS points, a schedule-strength rank (from `schedule_strength`, a dash when that file is missing), position chips, search and CSV.
`/streamers` lists kickers, defenses and punters for this week and the next two (through week 17), with
an average, a playoff-weeks average, and the in-house kicker/punter projection beside Sleeper's.
`/trades` is the trade calculator, with two more tabs fed by `trade_suggestions`: Suggested trades (Both gain
and Best for me, filters, a per-player protect toggle held only in page state, at most two rows per player
received with the rest under "more like this", and Open into the calculator through its URL) and Targets.

Navigation is four section hubs (`/my-league`, `/this-week`, `/rest-of-season`, `/stats`). To add a page,
add one entry to `TOOLS` in `src/routes/registry.tsx`: its route, hub card, nav highlight and back link
follow, and Home lists it. Set its `table` there to the export table the page is built on: a data
build that predates the table then shows "not published yet" in place of the page. Pages read
`useLeague().manifest`, and files through `fetchTable(manifest, table, key)`; never fetch a path of your own.
