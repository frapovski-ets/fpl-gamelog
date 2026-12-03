#!/usr/bin/env python3
"""Fetch Fantasy Premier League data and write public/data.json for the game-log app.

Uses only the Python standard library. Run it as often as you like; finished
gameweeks are cached in .cache/ so a normal run makes only a handful of requests:

    python3 sync.py            # refresh data
    python3 sync.py --full     # ignore the cache and refetch every gameweek
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://fantasy.premierleague.com/api"
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
OUT = ROOT / "public" / "data.json"

# Per-gameweek stats kept for each player, in this order (the app reads FIELDS).
FIELDS = [
    ("total_points", "pts"), ("minutes", "min"), ("goals_scored", "g"), ("assists", "a"),
    ("clean_sheets", "cs"), ("goals_conceded", "gc"), ("own_goals", "og"),
    ("penalties_saved", "ps"), ("penalties_missed", "pm"), ("yellow_cards", "yc"),
    ("red_cards", "rc"), ("saves", "sv"), ("bonus", "bon"), ("bps", "bps"),
    ("defensive_contribution", "dc"), ("clearances_blocks_interceptions", "cbi"),
    ("recoveries", "rec"), ("tackles", "tkl"), ("expected_goals", "xg"),
    ("expected_assists", "xa"), ("expected_goals_conceded", "xgc"), ("starts", "st"),
]


def get(path, retries=4):
    url = f"{API}/{path}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (fpl-gamelog personal app)"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # FPL is flaky around deadlines; back off and retry
            if attempt == retries - 1:
                raise RuntimeError(f"GET {url} failed: {e}") from e
            time.sleep(2 ** attempt * 2)


def num(v):
    if isinstance(v, str):
        try:
            v = float(v)
        except ValueError:
            return 0
    return round(v, 2) if isinstance(v, float) else v


def live_for(gw, final, full):
    """Gameweek live data; cached on disk once FPL has confirmed the gameweek."""
    path = CACHE / f"live_{gw}.json"
    if final and path.exists() and not full:
        return json.loads(path.read_text())
    data = get(f"event/{gw}/live/")
    if final:
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))
    time.sleep(0.3)  # be polite
    return data


def main():
    full = "--full" in sys.argv
    boot = get("bootstrap-static/")
    fixtures = get("fixtures/")

    events = boot["events"]
    current = next((e for e in events if e["is_current"]), None)
    started = [e for e in events if e["finished"] or e["is_current"]]

    stat_ids = [s["name"] for s in boot["element_stats"]]
    stat_labels = {s["name"]: s["label"] for s in boot["element_stats"]}
    # Point-scoring identifiers not in element_stats get readable labels too.
    stat_labels.setdefault("defensive_contribution", "Defensive contribution")
    ident_index = {}

    def ident(name):
        if name not in ident_index:
            ident_index[name] = len(ident_index)
        return ident_index[name]

    fx = {}
    bps_side = {}  # (fixture, element) -> team id, to place players who changed clubs
    for f in fixtures:
        fx[f["id"]] = [
            f["event"], f["team_h"], f["team_a"], f["team_h_score"], f["team_a_score"],
            f["team_h_difficulty"], f["team_a_difficulty"], f["kickoff_time"],
            bool(f["finished"] or f["finished_provisional"]), bool(f["started"]),
        ]
        for s in f.get("stats", []):
            if s["identifier"] == "bps":
                for side, team in (("h", f["team_h"]), ("a", f["team_a"])):
                    for row in s[side]:
                        bps_side[(f["id"], row["element"])] = team

    logs = {}
    team_of = {p["id"]: p["team"] for p in boot["elements"]}
    team_xg = {}  # (fixture, team) -> summed player xG; single-fixture gameweeks only
    for e in started:
        gw = e["id"]
        live = live_for(gw, e["finished"] and e["data_checked"], full)
        for el in live["elements"]:
            st = el["stats"]
            fx_ids = [x["fixture"] for x in el["explain"]]
            breakdown = [
                [x["fixture"], ident(s["identifier"]), s["value"], s["points"]]
                for x in el["explain"] for s in x["stats"] if s["points"] or s["identifier"] == "minutes"
            ]
            sides = [bps_side.get((fid, el["id"])) for fid in fx_ids]
            xg = num(st.get("expected_goals", 0))
            if len(fx_ids) == 1 and xg:
                key = (fx_ids[0], sides[0] or team_of.get(el["id"]))
                team_xg[key] = team_xg.get(key, 0) + xg
            logs.setdefault(str(el["id"]), []).append(
                [gw, fx_ids, [num(st.get(k, 0)) for k, _ in FIELDS], breakdown, sides]
            )

    # Append each side's xG to its fixture (null if unknown, e.g. a double gameweek).
    for fid, f in fx.items():
        if f[9]:
            f += [round(team_xg[(fid, f[1])], 2) if (fid, f[1]) in team_xg else None,
                  round(team_xg[(fid, f[2])], 2) if (fid, f[2]) in team_xg else None]
        else:
            f += [None, None]

    players = []
    for p in boot["elements"]:
        if p.get("removed"):
            continue
        players.append({
            "id": p["id"], "n": p["web_name"], "fn": f'{p["first_name"]} {p["second_name"]}',
            "t": p["team"], "p": p["element_type"], "c": p["now_cost"],
            "sel": num(p["selected_by_percent"]), "form": num(p["form"]),
            "ppg": num(p["points_per_game"]), "tp": p["total_points"],
            "s": p["status"], "news": p["news"], "ch": p["chance_of_playing_next_round"],
            "cc": p["cost_change_start"], "tin": p["transfers_in_event"], "tout": p["transfers_out_event"],
            "pen": p.get("penalties_order"),
        })

    data = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gw": current["id"] if current else 0,
        "gwFinal": bool(current and current["finished"] and current["data_checked"]),
        "nextDeadline": next((e["deadline_time"] for e in events if e["is_next"]), None),
        "teams": [[t["id"], t["short_name"], t["name"]] for t in boot["teams"]],
        "positions": {t["id"]: t["singular_name_short"] for t in boot["element_types"]},
        "fields": [short for _, short in FIELDS],
        "idents": [[name, stat_labels.get(name, name.replace("_", " ").capitalize())]
                   for name, _ in sorted(ident_index.items(), key=lambda kv: kv[1])],
        "fx": fx,
        "players": players,
        "logs": logs,
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(players)} players, {len(started)} gameweeks, "
          f"{OUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
