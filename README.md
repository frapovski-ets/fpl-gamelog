# FPL Game Logs

An ESPN-style player browser for Fantasy Premier League: a sortable player table, and a game log
for each player showing every gameweek's points, the stats behind them and the per-match points
breakdown.

## Run it locally

```bash
python3 sync.py                       # fetch the latest data into public/data.json (≈10 s)
python3 -m http.server 8000 -d public # then open http://localhost:8000
```

No dependencies beyond Python 3.9+. Re-run `sync.py` whenever you want fresh data; finished
gameweeks are cached in `.cache/`, so each refresh is only about four requests.

## Host it for free (GitHub Pages)

1. Push this folder to a GitHub repo.
2. In the repo: Settings > Pages > Source: **GitHub Actions**.
3. The workflow in `.github/workflows/refresh.yml` fetches data every 2 hours and redeploys.
   Use Actions > Refresh FPL data > Run workflow to refresh on demand (for example after bonus is confirmed).

## How it works

`sync.py` reads FPL's public (undocumented) API:

| Endpoint | Used for |
|---|---|
| `bootstrap-static/` | players, teams, prices, ownership, gameweek calendar |
| `fixtures/` | results, upcoming fixtures, difficulty ratings |
| `event/{gw}/live/` | every player's stats for a gameweek plus FPL's own points breakdown (`explain`) |

It writes one compact `public/data.json`; `public/index.html` is a static page that reads it.
The browser never calls FPL directly (FPL's API does not allow cross-site requests).

If FPL renames a field at the start of a season, adjust `FIELDS` in `sync.py`.

## Comparing players

Long-press a player in the main list to start selecting (tap up to five players, then
**Compare**), or open any player's game log and press **+ Compare**, then search for up to four more players
(with no search text it suggests the same-position players closest in price). The comparison
shows stats for the chosen range with the best value in each row shaded, the next five fixtures
and points by gameweek. Its URL (e.g. `#c411-12-366`) can be bookmarked or shared.
