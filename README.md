# kytv — self-refreshing playlist

A GitHub Actions job that keeps a KYTV/IP TV line alive and republishes a playlist you add **once**
to your Firestick. Your PC never has to be on.

## What's in here

| File | What it is |
|---|---|
| `refresh.py` | Logs into the shop, orders the $0 trial line when needed, rebuilds the playlists |
| `.github/workflows/refresh.yml` | Runs it every 6 hours and force-pushes the result |
| `kytv.m3u` | UK channels only (~1,030) — small, loads fast on a Fire TV |
| `kytv-live.m3u` | Every live channel (~28,000) |
| `kytv-movies.m3u` | Every film in the VOD library (~39,800) |
| `kytv-series-<genre>.m3u` | Series split by genre — 19 files (`us-tv`, `uk`, `netflix`, `disney`, `kids`, `anime-japanese`, …), 0.3–29 MB each |
| `lines.json` | Which line is live, its expiry, and all active lines |

All four are rebuilt from the same line each run and verified to play (`HTTP 206`, `video/mp4`).

Size reality check: the series file is huge because an M3U lists **one entry per episode**, not one per
show — inside a player it appears as hundreds of thousands of flat episodes, with no season grouping.
If that's unusable on your stick, use the Xtream Code login instead (server `http://serversx.net:80`,
username/password from `lines.json`) — that gives proper Series → Season → Episode. The trade-off is
that those credentials change when the line is replaced, while the `.m3u` URLs never do.

## Set it up (5 minutes)

1. **Create a public repo** on GitHub, e.g. `kytv`. Public matters: the raw URL is what your
   Firestick fetches, and private repos need a token.
2. **Add the two files** (the .m3u files are generated, don't upload them):
   - `Add file → Create new file`, name it exactly `refresh.py`, paste the contents, commit.
   - `Add file → Create new file`, name it exactly `.github/workflows/refresh.yml` — type the
     slashes, GitHub creates the folders — paste, commit.
3. **Actions tab → "I understand my workflows, go ahead and enable them"**, then open
   *refresh kytv playlist* → **Run workflow**. First run takes about a minute.
4. When it finishes, `kytv.m3u` and `kytv-live.m3u` appear in the repo. They refresh every 6 hours
   from then on, unattended.

## Your permanent URL

```
https://raw.githubusercontent.com/<your-user>/kytv/main/kytv.m3u          # UK only
https://raw.githubusercontent.com/<your-user>/kytv/main/kytv-live.m3u     # all live channels
```

Put that in IPTV Smarters / TiviMate on the Firestick as an **M3U URL** — once. It never changes,
because the job overwrites the file in place (single commit, force-pushed, so the repo stays small).

## Notes

- The shop account is embedded in `refresh.py` (it's a throwaway: `ky5gy4fws@guerrillamailblock.com`).
  If you'd rather keep it out of a public repo, put the two values in **Settings → Secrets and
  variables → Actions** as `KYTV_EMAIL` / `KYTV_PASSWORD` and change the top of `refresh.py` to
  `os.environ["KYTV_EMAIL"]` / `os.environ["KYTV_PASSWORD"]`.
- GitHub's scheduler can be 5–15 minutes late; the job only orders a new line when the current one
  is inside 3 hours of expiring, so it stays at one line and one order a day.
- If a run fails, the Actions log says why (usually the shop being slow — just re-run it).
- `KEEP` and `MIN_HOURS` at the top of `refresh.py` control how many lines it holds and how early
  it replaces them. `KEEP = 3` gives you three simultaneous streams.
