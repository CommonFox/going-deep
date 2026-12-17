# going-deep

A self-hosted fantasy football warehouse: raw archives from every public projection and ADP source,
loaded into DuckDB, with derived models on top. This file fixes the vocabulary those models share,
because several of these words are used loosely in the wider fantasy world and one of them
(**format**) means two different things depending on which layer you are standing in.

## Language

### League shape

**Format**:
Which positions a league's starting lineup requires — specifically whether a second quarterback can
start. Only two exist here: `1qb` and `superflex`. A format is not a scoring rule; it changes who is
worth drafting without changing what anyone scores.
_Avoid_: 2QB (that is one source's name for the superflex board), lineup type, league type

**Scoring basis**:
What a reception is worth, and the rest of the points table with it — `standard`, `half_ppr`, `ppr`.
Orthogonal to format: a league is half-PPR *and* superflex at the same time.
_Avoid_: scoring format (the raw sources use this label for both axes, which is the confusion this
pair of terms exists to prevent)

**Variant**:
`draft_strategy`'s word for a format when it is being run as a counterfactual — a league's real
format and the other one it could have had. Same two values as **format**, and it joins to them.
_Avoid_: scenario, mode

**Seat**:
Which position in the draft order a team picks from, 1 through `team_count`. In a snake draft the
seat determines the entire shape of a team's picks: seat 1 gets one pick at the top and then
back-to-back pairs, the middle seats get an even drip.
_Avoid_: draft position (that means where a *player* goes), pick number

### Value

**Replacement level**:
The points a freely available player at a position is expected to score — concretely, the last one
who still has to start somewhere in the league once every team's slots are filled. The zero point
against which a drafted player's value is measured.
_Avoid_: baseline, waiver level, the next guy at my next pick (that player is not free; taking him
costs a pick)

**Points over replacement**:
A player's points minus his position's replacement level. The only unit in which positions are
comparable, and the reason superflex changes a draft: it moves quarterback replacement level, not
quarterback scoring.
_Avoid_: VORP, value, surplus (that word is taken — see **Surplus**)

**Surplus**:
What a player returned relative to what his draft price implied he should. A judgement about the
*market*, where **points over replacement** is a judgement about the *player*.
_Avoid_: value, edge

**Availability**:
The share of a season a player is expected to be able to play, measured from his own history of
being on injured reserve. Distinct from **role**: availability is whether he *can* play, role is
whether he *would* be played.
_Avoid_: durability, health, expected games (that is one model's internal estimate, which conflates
availability with role), and never for draft supply — that is **survival probability**, which is a
fact about a draft room rather than about a player

**Role**:
How much a player would be used if fit — starter, committee back, backup. Already priced into every
external projection through its per-game term, which is why it must not be counted again as
availability. Assessed both as a snapshot and as a **role trend**: the week-to-week direction of its
underlying components — snap share, target share, air-yards share, WOPR, share of team carries,
depth-chart rank, starter flag — read as a rolling window against season-to-date, one delta per
metric rather than collapsed into a single "trending up" score, because a receiver whose snaps are
flat and targets are falling is a different player from one whose snaps are falling too.
_Avoid_: usage, opportunity, snap share (as synonyms for role itself — they remain the individual
evidence a role trend is built from); trend score, momentum (collapsing the per-metric deltas into
one number erases exactly the distinction the trend exists to preserve)

**Floor** / **Ceiling**:
A player's own pessimistic/optimistic quantile of expected output — the 10th/90th percentile of his
scoring distribution around a projection. Exists at season grain today (`inhouse_projections`'
`ppg_p10`/`ppg_p90` and `projected_points_floor`/`_ceiling`, `consensus.py`'s median/floor/ceiling
projections) and, from the weekly outcome distribution on, at weekly grain too — the same meaning,
whether fit by a model or read directly from a player's own game log. A fact about the player's own
distribution, never a threshold applied against his position as a whole; that is **ceiling rate** /
**floor rate**.
_Avoid_: upside, downside (informal, not the specific quantile), range, band (spent — see **Band**)

**Ceiling rate** / **Floor rate**:
How often a player's actual weekly score cleared a positional ceiling, or fell under a positional
floor — a fact about the player relative to his position's population that week, not about his own
distribution the way **Floor**/**Ceiling** are. The threshold itself is derived per (league, season,
position) from that position's own weekly scoring distribution, never hardcoded — a fixed "20
points" is a full-PPR running back's convention, and it is wrong for every other position and every
other scoring basis.
_Avoid_: boom rate, bust rate (both collide with `boom_bust.py`'s season-scale, draft-price-relative
outcome buckets, which is the reason this pair of terms exists instead)

### Drafting

**Board**:
Every draftable player for one league, priced in that league's scoring basis and roster slots. What
you read on draft night.
_Avoid_: rankings, cheat sheet, big board

**Draftable**:
Priced by the market (has a **consensus ADP**) *or* ranked inside the league's starter depth at
the position. The second arm is not redundant: a rookie can have no ADP at all and still be the
5th kicker on a board where 14 get rostered, and an ADP-only rule would drop him. Below this cut
sit third-string quarterbacks and camp-body kickers, whom a build counts rather than names.
_Avoid_: rosterable, relevant, in range

**ADP**:
Average draft position — the mean pick at which a player actually went, across many real drafts in
a stated format. A market price, never a projection or an opinion.
_Avoid_: rank, consensus rank

**Plan**:
A claim about roster construction rather than about a player: which positions to take in the first
five rounds. Scored on the whole roster it produces, not on those five picks.
_Avoid_: strategy (too broad — a plan is specifically an opening)

**Composition**:
A **plan** stated as counts without an order — "two quarterbacks and three running backs". The unit
most plan questions are actually asked in, since ADP resolves the ordering the way a human would.
_Avoid_: build, roster construction

**Ordering**:
A **plan** stated as a specific sequence — quarterback first, then two backs. Only worth
distinguishing from **composition** where the sequence itself is the claim being tested.
_Avoid_: draft order (that means **seat** ordering, not position ordering)

**Band**:
Every **plan** sharing one position's count — "the openings that take two quarterbacks" — scored
as the mean of its members. The unit composition guidance is stated in, because the plan table's
own dispersion says the leading compositions sit within simulation noise of each other, while the
bands underneath them are far apart. A band is never a recommendation to draft a specific player.
_Avoid_: bucket, tier (the **board** already spends *tier* on an offensive line's grade)

**Field**:
The other teams in a simulated draft, and how they behave. A field drafting straight off ADP is the
friendliest possible room, because the focal team is the only one deviating.
_Avoid_: opponents, league mates

**Survival probability**:
How likely a player is to still be undrafted at a given pick. A fact about supply in a draft room,
and nothing to do with **availability**, which is how much of a season he can play — the word is
already spent, and the collision is why this term exists. `draft_availability` predates the
distinction and still carries the older name; nothing a drafter reads does.
_Avoid_: availability, p_available, still on the board (that is an observation, not a probability)

**Cost of waiting**:
The points over replacement expected to be lost by passing on a player at one turn and hoping he
lasts to the seat's next one. Combines his **survival probability** with the drop-off to whoever
would be left at his position, so a deep position is cheap to wait on even when the individual
player is likely to go, and a cliff is expensive even when he will probably last. Zero at the
turn, where the two picks are adjacent and there is no gap to survive.
_Avoid_: urgency, opportunity cost, need (that is a roster question, not a supply one)

**Cliff**:
The largest drop in points over replacement between two consecutive players still available at a
position, looked for among the next few rather than the whole remaining tail. How many sit above
it is what says a position is thin or deep — a fact about the position, where **cost of waiting**
is a fact about a player. Below the last player at a position the drop is his own points over
replacement, because replacement level is zero by construction.
_Avoid_: tier (already spent on an offensive line's grade), run (that is what a room does, not
what a board looks like)

**Late position**:
A position whose supply outlasts the draft: one starting slot, dozens on the **board**, and
replacement level flat behind the first few — kicker and defense, plus the punter in the league
that starts one. **Cost of waiting** cannot price one, because it weighs a single player's chance
of being taken against the drop behind him, and the answer for a late position is always that
someone almost as good is there ten rounds later. So they are *held* rather than repriced: kept
off the default board and out of the **cliff** block until one round remains for each late slot
the league starts, and shown in full the moment a drafter narrows the board to one by name. The
values themselves are untouched — a starting kicker really does clear replacement level, and the
hold is a claim about when to ask, not about what he is worth.
_Avoid_: streaming position, low-value position, non-skill position (all three are claims about
value, and the value is not what is in dispute)

### Weekly context

**Projection**:
A player's expected points for an entire season — the default meaning of "projection" everywhere in
this warehouse unless qualified otherwise (`consensus_projections`, `inhouse_projections`,
`draft_board`). Contrast **Weekly projection**.
_Avoid_: forecast, estimate (both used loosely for either grain — say which one)

**Weekly projection**:
A player's expected points for a single week: the axis `weekly_projections` and the entire in-season
roadmap turn on. Not a slice of a **projection** — it is sourced and computed separately (Sleeper's
and FantasyPros' own weekly numbers; for kickers and punters on the lineup page, the in-house
`kicker_punter_weekly`), and the two grains are never blended into each other.
_Avoid_: projection alone, when the grain matters and isn't already clear from context

**Matchup**:
The head-to-head pairing between two fantasy rosters in a given week, exactly as Sleeper and ESPN
mean it (`sleeper_matchups`, `espn_matchups`) and as `src/gameday/storylines.py` is built around it —
"which matchups are still in question," grouped by `matchup_id`. Reserved for that pairing alone.
_Avoid_: using this word for **defense vs. position** — a real defense's effectiveness against a
position is a different concept, and this entry exists specifically to stop the drift onto it

**Defense vs. position**:
How a defense has actually performed against a position, as of a given week — points allowed per
game relative to league average, scored under each league's own coefficients, with a season-to-date
figure and a recency-windowed figure kept apart rather than blended. An empirical fact about what
has happened, not a prediction of what will.
_Avoid_: matchup (already spent — see **Matchup**); DvP is fine as shorthand in code or comments,
but is not the term of record here

**Close call**:
A starting slot whose starter and best eligible bench alternative land within
`_CLOSE_CALL_MARGIN_POINTS` (3.0 points) of each other in `optimal_lineup.py`. The margin alone is
the flag; the *explanation* — which `weekly_player_context` inputs favor which player, field by
field — is a separate, later concept (#109) layered on top of the same flag, never a blend of the
two into one verdict.
_Avoid_: using this to describe any other kind of tie or near-tie in the warehouse — reserved for
this one lineup-slot comparison
