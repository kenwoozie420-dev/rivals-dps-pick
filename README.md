<p align="center"><img src="assets/logo.png" width="96" alt="Rivals DPS Pick logo"></p>

<h1 align="center">Rivals DPS Pick</h1>

<p align="center">A small Windows overlay for Marvel Rivals that tells you the best hero to pick
(DPS first, also Tank and Support) against the enemy team, using the live meta.</p>

<p align="center"><a href="https://github.com/kenwoozie420-dev/rivals-dps-pick/releases/download/latest/RivalsDPSPick.exe"><b>⬇ Download RivalsDPSPick.exe</b></a></p>

---

## Quick start

1. Download `RivalsDPSPick.exe` and run it. Windows SmartScreen may warn that the publisher is
   unknown (the exe isn't code-signed): click **More info → Run anyway**.
2. Set Marvel Rivals to **Borderless** or **Windowed** display mode, so the app can sit on top.
3. During the draft, fill in the three rows in order: **1. Bans** (3 + 3), **2. Your team**,
   **3. Enemy team**. Click portraits or just type a hero name and press **Enter**.
4. Read the **Best picks** on the right. Press **Insert** to hide the window and go back to the game.

## Everyday use

| Action | How |
|---|---|
| Show / hide the app in game | **Insert** (change it in ⚙ → Show/hide key) |
| Add a hero to the active row | Click its portrait, or type 2–3 letters + **Enter** |
| Switch the active row | Click the row, or click an empty slot in it |
| Enemy swapped a hero | **1–6** (enemy slot) → type the new hero → **Enter** |
| Teammate swapped | **Ctrl+1–5** → type → **Enter** |
| Swap with the mouse | Click the slot (yellow frame), then click the new hero |
| Remove a hero | Right-click its slot |
| Ban in one click | Use the **Most banned** row shown during the ban step |
| Mark heroes you play | Right-click a portrait (★). Starred heroes get a boost |
| Back to the game | **Esc** (clears the search first). In overlay mode the window stays visible and never takes the keyboard from the game, except while you type in the search box |
| New match | **New match** button or **Ctrl+R** |
| Top overlay (bans, enemy, your team + top 3 picks) | ⚙ → Display → **Top overlay**. Stays on screen without taking the keyboard, updates on every Tab. Drag it anywhere, double-click to open the full app, right-click for map, **Won / Lost** and new match |
| Counter for each enemy | The small green badge on each enemy portrait in the top overlay is the best answer to that hero (your ★ heroes first). Hover for the reason |
| Enemy swapped | The top overlay blinks orange and says `Switch to X? (+1.4)` or `Stay on Y` for the hero you play |
| Team-Ups | ⚡ next to a pick means it makes a Team-Up with your team; active Team-Ups show under the teams (Season 11.5 list in `teamups.json`) |
| Map / mode | **🗺 Map** button (or right-click the top overlay): picks get a small nudge for Convoy, Domination or Convergence |
| Log a result | Click the hero you played (▶ played), then **Won** / **Lost** |
| Fill your ★ pool from rivalsdata | ⚙ → **Hero pool**: open your profile in the browser, Ctrl+A, Ctrl+C, paste, **Detect** |
| See or reset your record | ⚙ → **My stats** (per hero and per enemy comp type, **Reset stats** button) |

Short names work when typing: `sl` Star-Lord, `ws` Winter Soldier, `cnd` Cloak & Dagger,
`hulk`, `doc`, `jeff`, `pool`.

**⚙ Settings** opens a full screen over the app, with categories on the left: Display (overlay on top,
compact, mini overlay, only ★ heroes), Show/hide key, Profile, Hero pool (import from your rivalsdata
profile with W-L per hero), My stats (with Reset), Meta data, Updates, About. **Esc** or **← Back** closes it.

**Recent changes**: under the comp line you see the last 3 swaps (e.g. `Enemy: Hela → Iron Man`),
and picks that entered the top 3 after a swap get a **NEW** badge.

**Match history** is stored locally in `history.jsonl` in the data folder. Every match is saved with
both teams, bans and the map: with **Won / Lost**, or automatically (result "?") when you start a new
match or when a Tab read shows two new teams. Set missing results in ⚙ → **My stats** → Last matches,
which also shows your record per map. After 3+ games on a hero, your own win rate on it nudges its
score up or down (up to ±1), shown as `you: 5W 2L`.

**Tab scoreboard (opt-in, off by default)**: in ⚙ → Tab scoreboard you can let the app fill both teams
Each Tab press also reads the player names next to the portraits (with Windows' built-in OCR). Hover a hero in the top strip to see who plays it. Your row is found by its gold badge, or by your linked profile name.
If Windows hides the Tab key from the app while the game is in front, the app still works: every 0.6 s it looks only at the narrow column where your gold row badge appears, and reads the scoreboard as soon as it shows up.
every time you hold Tab in a match. It only takes a normal screenshot of your monitor while Tab is held
in Marvel Rivals and compares the 12 portraits with ones you taught it (pick the hero once per hero
in that same page). It never reads the game's memory, files or network. Enemy heroes shown as "?" are
left empty. NetEase hasn't said whether automatic screen reading is allowed: turning it on is your call.
Use Borderless or Windowed mode.
You can also skip teaching: put scoreboard portraits in ⚙ → Tab scoreboard → **Open icons folder**, named
after the hero (`Hela.png`, `Hela-Lord.png`, `Hela-Champion.gif`; animated files use several frames), then
press **Reload icons**. **Download hero icons** saves the in-game hero avatars listed on rivalskins.com into that
folder on your computer (they are not part of this repository), so most heroes are known without teaching.

## How picks are scored

Each hero you can still pick gets:

1. **Meta**: win rate from [rivalsdata.com](https://rivalsdata.com/stats) (small samples are
   pulled toward 50%) plus a bonus for its tier. Checked every hour while the app runs and downloaded
   every 6 hours, cached, with a bundled snapshot as a fallback. Tier changes after a patch show up on
   the top overlay.
2. **Counters**: matchup rules in `heroes.json` (for example hitscan beats flyers, divers are weak
   to crowd control). The **Meta ↔ Counters** slider sets the balance.
3. **Comp shape**: the enemy comp is labeled (for example *Triple tank (3-1-2) · Brawl comp*) and
   picks get a boost against lopsided comps: anti-tank vs triple tank, backline divers vs triple
   support, burst vs triple DPS.
4. **Your pool**: ★ heroes get a small boost.
5. **Team-Ups**: +0.4 for each Team-Up the hero makes with your current team (two at most).
6. **Map mode** (if picked): small hand-written nudges by hero tag, in `maps.json` (for example poke and
   hitscan on Convoy, brawl and sustain on Domination). These are rough guesses: edit them freely.

Banned heroes and heroes already on your team are skipped. Both teams can play the same hero.
When 4 or more teammates are entered, a yellow bar says which role your team is missing.

Counter rules exist for DPS heroes only; Tank and Support picks use the meta alone.

## Profile

**⚙ → Change rivalsdata profile** (or the profile button) takes your
`rivalsdata.com/player/<UID>` link. The header then shows your name, rank and season win rate.
Per-hero stats from your profile aren't used: rivalsdata only serves those through a private,
bot-protected API.

## Updates

The app checks GitHub for a newer build on start. When there is one, an orange **⬆ Update** button
appears: click it, and the app downloads the new exe, replaces itself and restarts. You can also
use **⚙ → Check for app updates**. This needs the repository to be public.

## Safety

Everything is entered by you. The app does **not** read game memory, network traffic or your
screen, and it never touches the game process. The show/hide key works by checking whether the key
is pressed about 25 times a second; there is no keyboard hook. The default, **Insert**, isn't used by
Steam (F12 screenshot, Shift+Tab overlay) or by Marvel Rivals' default controls. NetEase has banned tools that inject into the game or reveal hidden information
(Blitz in Feb 2025, and the Fair Play Notice of Dec 10, 2026); this app does neither.

## Customizing

Your files live in `%APPDATA%\RivalsDPSPick`:

- `heroes.json`: hero tags and counter rules. Edit and restart; delete it to get the defaults back.
  Tags: `tank`, `dive`, `brawl`, `poke`, `flyer`, `melee`, `hitscan`, `burst`, `barrier`,
  `sustain`, `cc`, `zone`, `squishy`. Heroes marked `"confidence": "low"` are rough guesses.
- `portraits\<slug>.png`: your own image for a hero (for example `spider-man.png`) wins over the
  bundled one. Heroes released after your build are downloaded from the wiki.
- `settings.json`: profile, ★ pool, show/hide key, overlay and compact settings.
- `meta_cache.json`: the last meta download.
- `teamups.json`, `maps.json`: put a copy here to change Team-Ups, maps or the per-mode nudges (the
  bundled files are in `rivals_pick/data`).
- `history.jsonl`: your matches.

## Building from source

```
python -m pip install -r requirements-dev.txt
python -m pytest -q
python run.py
```

Every push to `main` runs the tests and builds `RivalsDPSPick.exe` on GitHub Actions (Windows),
then publishes it to the **latest** release. Pushing a tag like `v1.0.0` also makes a versioned
release. The window uses PySide6 (Qt).

## Credits

Meta data: [rivalsdata.com](https://rivalsdata.com). Hero portraits: the
[Marvel Rivals wiki](https://marvelrivals.fandom.com). Not affiliated with NetEase, Marvel,
rivalsdata.com or Fandom.
