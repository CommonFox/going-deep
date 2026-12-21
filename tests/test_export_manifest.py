"""The export manifest — issue #126, under the front-end-rebuild epic (#111).

`build_manifest` is pure: given the list of (table, league_key, season, week) combinations the
build actually wrote and a build timestamp, it returns the JSON-ready manifest document. No
warehouse, no file I/O — those belong to the runnable edge in `src/export/build.py`.
"""

import numpy as np

from src.export.manifest import build_manifest, generation_id

EXTRA = {
    "commit": "abc1234",
    "tables": ["optimal_lineup"],
    "current_week": [{"league_key": "sleeper", "season": 2026, "week": 2}],
}


# 7. schema_version and built_at pass through unchanged — the manifest doesn't own either value,
#    it just carries what the build tells it.
def test_schema_version_and_built_at_pass_through_unchanged():
    manifest = build_manifest(
        available=[], schema_version=3, built_at="2026-09-17T12:00:00+00:00", **EXTRA
    )

    assert manifest["schema_version"] == 3
    assert manifest["built_at"] == "2026-09-17T12:00:00+00:00"


# 8. One `available` entry per combination passed in, with season/week coming out as plain ints
#    even if a numpy scalar slipped through from a DataFrame upstream — a numpy.int64 in the
#    manifest would make `json.dumps` raise the same way it would in a per-table export file.
def test_available_has_one_entry_per_combination_with_native_int_types():
    manifest = build_manifest(
        available=[
            {"table": "optimal_lineup", "league_key": "sleeper", "season": np.int64(2026), "week": np.int64(2)},
        ],
        schema_version=1,
        built_at="2026-09-17T12:00:00+00:00",
        **EXTRA,
    )

    entry = manifest["available"][0]
    assert entry == {"table": "optimal_lineup", "league_key": "sleeper", "season": 2026, "week": 2}
    assert type(entry["season"]) is int
    assert type(entry["week"]) is int


# 9. `available` is sorted by (table, league_key, season, week) regardless of input order, so the
#    manifest is byte-identical across reruns even if the build loop's own iteration order ever
#    changes.
def test_available_is_sorted_by_table_league_season_week():
    manifest = build_manifest(
        available=[
            {"table": "waiver_rankings", "league_key": "sleeper", "season": 2026, "week": 2},
            {"table": "optimal_lineup", "league_key": "espn", "season": 2026, "week": 3},
            {"table": "optimal_lineup", "league_key": "espn", "season": 2026, "week": 2},
        ],
        schema_version=1,
        built_at="2026-09-17T12:00:00+00:00",
        **EXTRA,
    )

    ordered = [(e["table"], e["league_key"], e["season"], e["week"]) for e in manifest["available"]]
    assert ordered == [
        ("optimal_lineup", "espn", 2026, 2),
        ("optimal_lineup", "espn", 2026, 3),
        ("waiver_rankings", "sleeper", 2026, 2),
    ]


# 10. The generation id is the build time and the commit, so two builds never share a generation
#     path and the id is safe inside a blob pathname.
def test_generation_id_is_built_at_and_commit():
    assert generation_id("2026-09-17T12:00:00+00:00", "abc1234") == "20260917T120000Z-abc1234"


# 11. The manifest is the pointer: it names its generation, commit, expected tables and each
#     league's current week, so a page builds every path from this one document.
def test_manifest_names_generation_commit_tables_and_current_week():
    manifest = build_manifest(
        available=[], schema_version=1, built_at="2026-09-17T12:00:00+00:00",
        commit="abc1234",
        tables=["waiver_rankings", "optimal_lineup"],
        current_week=[{"league_key": "sleeper", "season": 2026, "week": 2}],
    )

    assert manifest["generation"] == "20260917T120000Z-abc1234"
    assert manifest["commit"] == "abc1234"
    assert manifest["tables"] == ["optimal_lineup", "waiver_rankings"]
    assert manifest["current_week"] == [{"league_key": "sleeper", "season": 2026, "week": 2}]


# 12. Two builds in the same second get different generations, so the second never writes into the
#     first's path.
def test_generation_ids_differ_for_builds_in_the_same_second():
    first = generation_id("2026-09-17T12:00:00.100000+00:00", "abc1234")
    second = generation_id("2026-09-17T12:00:00.900000+00:00", "abc1234")

    assert first != second


# 13. The build's manifest takes its current week from the Sleeper state alone. Monday 5:30 PM
#     Mountain is already Tuesday in UTC; the built_at stamp is that UTC moment and the state is
#     still week 15, and the manifest says week 15.
def test_the_built_manifest_reads_the_state_week_not_the_clock():
    from src.export.build import assemble_manifest

    manifest = assemble_manifest(
        available=[], built_at="2026-12-22T00:30:00.000000+00:00", commit="abc1234",
        current_week=[{"league_key": "sleeper", "season": 2026, "week": 15}],
    )

    assert manifest["current_week"] == [{"league_key": "sleeper", "season": 2026, "week": 15}]


# 14. Through build_export itself: Monday 5:30 PM Mountain is Tuesday in UTC, the schedule says
#     week 16 is the next to play, and Sleeper's state still says 15. The emitted manifest says 15.
def test_build_export_takes_the_week_from_the_sleeper_state_not_the_schedule(tmp_path, monkeypatch):
    import json
    from datetime import datetime

    import pandas as pd

    from src.export import build

    def fake_q(sql, params=None):
        if "FROM sleeper_nfl_state" in sql:
            return pd.DataFrame({"week": [15]})
        if "FROM league_settings" in sql:
            return pd.DataFrame({"league_key": ["sleeper"], "season": [2026]})
        if "FROM schedules" in sql:
            return pd.DataFrame({"week": [15, 16], "ends": ["2026-12-21", "2026-12-28"]})
        return pd.DataFrame({"league_key": [], "season": [], "week": [], "as_of_week": []})

    class TuesdayUtc(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 22, 0, 30, tzinfo=tz)

    monkeypatch.setattr(build, "datetime", TuesdayUtc)
    monkeypatch.setattr(build, "q", fake_q)
    monkeypatch.setattr(build, "EXPORT_PATH", tmp_path)
    monkeypatch.setattr(build, "_trade_inputs_files", lambda: [])
    monkeypatch.setattr(build, "_trade_suggestions_files", lambda: [])

    build.build_export()

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["current_week"] == [{"league_key": "sleeper", "season": 2026, "week": 15}]


# 15. The coverage gate and the manifest read the same Sleeper-backed week through one loader, so
#     the gate checks the week the export will publish (and its as-of override still applies).
def test_the_gate_and_the_manifest_share_one_week_loader(monkeypatch):
    import pandas as pd

    from src.export import build, gate

    monkeypatch.setattr(build, "q", lambda sql, params=None: (
        pd.DataFrame({"week": [15]}) if "sleeper_nfl_state" in sql
        else pd.DataFrame({"league_key": ["sleeper"], "season": [2026]})
    ))
    seen = {}
    monkeypatch.setattr(gate, "problems", lambda entries, *rest: seen.setdefault("entries", entries) and [])
    monkeypatch.setattr("src.query.q", lambda sql, params=None: pd.DataFrame(
        {"season": [], "week": [], "league_key": []}))
    monkeypatch.setattr(gate.fetch_log, "current_build_id", lambda: None)

    gate.main()
    assert seen["entries"] == [{"league_key": "sleeper", "season": 2026, "week": 15}]

    monkeypatch.setenv("GOING_DEEP_AS_OF_WEEK", "16")
    seen.clear()
    gate.main()
    assert seen["entries"][0]["week"] == 16


# 16. The build's manifest carries exactly what the shared loader returns, so the gate and the
#     export cannot read the week through two different queries (GOD-69 week-loader-not-shared).
def test_build_export_publishes_the_shared_loaders_week(tmp_path, monkeypatch):
    import json

    import pandas as pd

    from src.export import build

    monkeypatch.setattr(build, "q", lambda sql, params=None: pd.DataFrame(
        {"league_key": [], "season": [], "week": [], "as_of_week": []}))
    monkeypatch.setattr(build, "current_week_from_warehouse",
                        lambda: [{"league_key": "from-loader", "season": 2026, "week": 9}])
    monkeypatch.setattr(build, "EXPORT_PATH", tmp_path)
    monkeypatch.setattr(build, "_trade_inputs_files", lambda: [])
    monkeypatch.setattr(build, "_trade_suggestions_files", lambda: [])

    build.build_export()

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["current_week"] == [{"league_key": "from-loader", "season": 2026, "week": 9}]
