# Rivals DPS Pick

A small Windows app for Marvel Rivals. Enter the draft in order (**1. Bans**, 3 per team, **2. Your team**,
**3. Enemy team**) by clicking hero portraits, and it suggests the best DPS (or tank / support)
picks for that match.

## Hero portraits

The in-game hero icons ship inside the app (sourced from the Marvel Rivals fandom wiki). To use your
own image, drop `<slug>.png` (for example `spider-man.png`) in `%APPDATA%\\RivalsDPSPick\\portraits`;
it always wins. Heroes released after this build are downloaded from the wiki on first run, and show
as a colored tile with initials until then.

## Fast drafting

- **Most banned** (during step 1): the 8 most-banned heroes in the current meta, one click to ban.
- **Swaps**: click a hero's slot on the right (it gets a yellow frame), then click the new hero.
  Right-click a slot to remove it. If a team is already full, a new hero replaces the last one of
  the same role.
- **Odd comps**: the enemy comp shows its shape (for example *Triple tank (3-1-2)*), and picks get
  a boost against it: anti-tank heroes vs triple tank, burst/backline divers vs triple support,
  burst vs triple DPS. With 4+ teammates entered, a yellow bar suggests the role your team is missing.

## Keyboard (fastest for mid-match swaps)

- **1–6**: select an enemy slot, then type 2–3 letters of the new hero and press **Enter**
- **Ctrl+1–5**: same for your team
- Typing a hero + **Enter** with no slot selected adds it to the current step
- **Esc** clears the search, then hides the window (back to the game)
- Short names work: `sl` Star-Lord, `ws` Winter Soldier, `cnd` Cloak & Dagger, `hulk`, `doc`
- **Compact** hides the portrait grid so only the slots, typing box and picks remain

## Overlay (F12)

Press **F12** anywhere, including in game, to show or hide the window. With **Overlay** ticked
(the default) the window stays on top of the game and is slightly see-through. Run the game in
**Borderless** or **Windowed** display mode; in exclusive Fullscreen, Windows can't draw another
window over the game. The app is a separate window: it doesn't hook into or draw inside the game.
Windows reserves F12 for debuggers, so instead of a registered hotkey the app checks F12's
pressed state about 25 times a second (no keyboard hook).
F12 is also Steam's default screenshot key; if that bothers you, change Steam's key.

## Your profile and hero pool

Click **Link rivalsdata profile** and paste your rivalsdata.com profile link (or UID). The header then
shows your name, rank and season win rate. Right-click any portrait to star it as part of your hero
pool: starred heroes get a small boost in the suggestions, and **Only my pool** limits suggestions to
them. (Per-hero stats from your profile aren't used: rivalsdata only serves those through its private,
bot-protected API.)

## How it decides

Each available hero gets a score from two parts:

1. **Meta** from [rivalsdata.com](https://rivalsdata.com/stats): win rate (small samples are pulled
   toward 50%) plus a bonus for its tier. The app refreshes this at most every 12 hours and caches it.
   If the site can't be reached it uses the last cache, then the snapshot bundled in the app.
2. **Counters**: hand-written matchup rules in `heroes.json` (for example "hitscan is good vs flyers",
   "divers are weak vs crowd control"). rivalsdata.com's own Counters page is still "Coming Soon";
   once it ships, the app can switch to that data.

The slider in the app sets how much counters matter compared with meta.

Banned heroes and heroes already on your team are skipped. The enemy having a hero doesn't stop you
from picking it too.

## Safety

Everything is entered by hand. The app does **not** read game memory, network traffic or your screen.
NetEase's Fair Play Notice of Dec 10, 2026 says plugins that read hidden ban/pick info are cheating
and can get accounts banned, so automatic detection is deliberately left out.

## Editing the counters

On first run the app copies `heroes.json` to `%APPDATA%\RivalsDPSPick\heroes.json`. Edit that file
(tags, `strong_vs_tags`, `weak_vs_tags`, `strong_vs`, `weak_vs`) and restart the app.
Delete it to go back to the defaults. Heroes marked `"confidence": "low"` are rough guesses.

Tags used: `tank`, `dive`, `brawl`, `poke`, `flyer`, `melee`, `hitscan`, `burst`, `barrier`,
`sustain`, `cc`, `zone`, `squishy`.

## Getting the .exe

Download `RivalsDPSPick.exe` from the **Latest build** release on the Releases page. Every push to
`main` rebuilds it on GitHub Actions. Pushing a tag like `v0.1.0` also makes a versioned release.

Windows SmartScreen may warn that the exe is from an unknown publisher, because it isn't code-signed.
Click **More info**, then **Run anyway**.

## Running from source

```
python -m pip install -r requirements-dev.txt
python -m pytest -q
python run.py
```

The window is built with PySide6 (Qt).

Not affiliated with NetEase, Marvel or rivalsdata.com.
