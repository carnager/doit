# How doit works

## Why

rofi/dmenu speak *strings*. Everything is a line, metadata gets smuggled
through delimiters, and scripts re-parse their own output to find out what you
picked. doit speaks **items**:

```json
{"title":"Firefox","subtitle":"Browse the web","icon":"firefox",
 "keywords":["browser"],"exec":"firefox","actions":[{"title":"Private window","exec":"firefox --private-window"}],
 "badge":"app","data":{"anything":"you want back"}}
```

Plain lines still work, so it's a drop-in dmenu.

## Highlights

- **Fast.** Rust, no toolkit. wlr-layer-shell + shm, tiny-skia, cosmic-text.
  Fonts and the icon theme load on background threads while the
  Wayland connection comes up. The font list is cached on disk and pruned to
  one face per fallback family, so fonts are ready in ~3 ms instead of ~30, visible icons rasterize in parallel, providers
  stream results in. Warm redraws take about 1 ms.
- **Crisp.** Fractional scaling (`wp_fractional_scale_v1` + viewporter), full
  text shaping with font fallback, emoji, RTL. SVG and PNG icons from your
  freedesktop icon theme, with tidy letter tiles when an icon is missing.
- **Smart ranking.** [nucleo](https://github.com/helix-editor/nucleo) fuzzy
  matching (from Helix) across title, keywords and subtitle, weighted, plus
  frecency.
- **Live providers.** Any executable can be a provider. It gets every
  keystroke as JSON and answers with items: calculators, window switchers,
  web search, clipboard history, password stores…
- **Prefix routing.** Type `=` for calc or `!` for the power menu. The prefix
  turns into a pill; backspace on the pill leaves the mode. `?` lists every
  mode with its trigger.
- **Actions.** <kbd>Tab</kbd> or <kbd>→</kbd> opens secondary actions
  (e.g. *Close window*, desktop-file actions like *New private window*).
- **Themeable.** Layered TOML themes. Ships with `midnight` (default),
  `daylight`, `nord` and `gruvbox`. Override any single key inline.

## Install

```sh
cargo build --release
install -Dm755 target/release/doit ~/.local/bin/doit
```

Needs a compositor with `wlr-layer-shell` (niri, sway, Hyprland, river,
labwc, wayfire, KDE, COSMIC, …).

niri:

```kdl
binds {
    Mod+D { spawn "doit"; }
}
```

## Usage

```sh
doit                         # applications (default)
doit -m apps,run             # apps + $PATH binaries (type ">" for run)
doit -m windows              # a provider from config.toml
ls | doit -p files           # dmenu mode (auto when stdin is a pipe)
doit -f json < items.jsonl   # get the full item back as JSON
```

| flag | |
|---|---|
| `-m, --modes a,b` | `apps`, `run`, or provider names |
| `-d, --dmenu` | force reading items from stdin |
| `-p, --prompt` | label pill in the input |
| `--placeholder` | placeholder text |
| `-q, --query` | initial query |
| `-t, --theme` | theme name or path to `.toml` |
| `-f, --format` | `plain` (title), `json`, `id`, `index` |
| `-P, --provider CMD` | run a provider just for this invocation, no config needed |
| `--no-exec` | print the selection even if it has `exec` |
| `--no-custom` | disallow returning free-form input |
| `--history NAME` | enable frecency for a dmenu list |
| `-l, --lines` / `-w, --width` | override theme size (`-l 0`: just the input) |
| `-M, --multi` | mark items with <kbd>Ctrl</kbd>+<kbd>Space</kbd>; Enter returns all marked |
| `--password` | masked input; Enter returns what was typed |
| `-a, --auto-select` | accept as soon as one item is left |
| `-s, --select TITLE` | preselect an item |
| `--message TEXT` | a line in the footer |
| `--switcher [prev]` | Alt+Tab style: Tab cycles, releasing the held modifier accepts, the second item starts selected; launching it again while open moves the selection instead of closing |
| `--plugins` | every mode with its trigger, on or off |
| `--enable NAME`, `--disable NAME` | turn a mode on or off (what `?` does) |
| `--list-themes`, `--dump-theme` | |

Exit status: `0` selected, `1` cancelled, `2` error, `10`–`18` when accepted
with <kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd> (the selection is printed, never
run, so scripts can branch on the key).

Starting the launcher while one is open closes it, so the same keybind opens and
dismisses it. dmenu calls from scripts are exempt.

### Keys

| key | |
|---|---|
| <kbd>↵</kbd> | open / select |
| <kbd>Ctrl</kbd>+<kbd>↵</kbd> | return the typed text as-is |
| <kbd>Tab</kbd>, <kbd>→</kbd> at end of input | actions (Tab moves down if there are none; for some items it runs one right away, the footer says which) |
| <kbd>←</kbd> | back: out of the actions, or up a drill-down (an artist, a show) when nothing was typed since or the cursor is at the start; in a grid, from the first column |
| <kbd>↑</kbd> <kbd>↓</kbd>, <kbd>Ctrl</kbd>+<kbd>N</kbd>/<kbd>P</kbd>/<kbd>J</kbd>/<kbd>K</kbd> | move |
| <kbd>PgUp</kbd> <kbd>PgDn</kbd>, <kbd>Ctrl</kbd>+<kbd>Home</kbd>/<kbd>End</kbd> | jump |
| <kbd>Ctrl</kbd>+<kbd>W</kbd> / <kbd>Ctrl</kbd>+<kbd>⌫</kbd>, <kbd>Ctrl</kbd>+<kbd>U</kbd> | delete word / to start |
| <kbd>Ctrl</kbd>+<kbd>A</kbd>/<kbd>E</kbd>/<kbd>B</kbd>/<kbd>F</kbd>, <kbd>Alt</kbd>+<kbd>B</kbd>/<kbd>F</kbd> | emacs-style cursor |
| <kbd>Ctrl</kbd>+<kbd>V</kbd>, <kbd>Shift</kbd>+<kbd>Insert</kbd> | paste |
| <kbd>Ctrl</kbd>+<kbd>Space</kbd> | mark (with `-M`) |
| <kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>9</kbd> | accept with exit status 10…18 |
| arrows in a grid | move between cells |
| <kbd>Esc</kbd> | back / close |
| mouse | hover, click to open, right-click for actions, wheel to scroll, click outside to close |

## Item format

Every field except `title` is optional.

| field | type | |
|---|---|---|
| `title` | string | main text, fuzzy matched |
| `subtitle` | string | second line, matched with lower weight |
| `icon` | string | icon-theme name, absolute path (svg/png), or `text:…` to draw a character (an emoji) |
| `keywords` | [string] | hidden match terms |
| `exec` | string | shell command run on activation; without it the item is printed |
| `terminal` | bool | run `exec` in your terminal |
| `actions` | [{title, exec?, subtitle?, icon?, id?, direct?}] | secondary actions (Tab); `subtitle` defaults to the command, `""` hides it; Tab runs a `direct` one right away, right-click still lists them all |
| `badge` | string | small label on the right |
| `id` | string | stable identity for frecency and `-f id` |
| `sticky` | bool | never filtered out |
| `bias` | number | added to the ranking score |
| `data` | any | opaque, echoed back with `-f json` |
| `verb` | string | label for Enter, e.g. `Play` |
| `progress` | 0–1 | a thin progress bar on the icon |
| `keep_open` | bool | stay open after activating (remote-control items); also on actions |
| `set_query` | string | activating replaces the query instead (drill down); the provider's prefix is kept |

## Providers

A provider is any command. doit starts it once and keeps it running. A bare
name in `exec` is looked up in `~/.config/doit/providers`, then
`/usr/lib/doit/providers` (the bundled ones, when installed as a package),
then `$PATH`.

**doit → provider** (stdin), on every query change, coalesced:

```json
{"query":"2+2"}
```

**provider → doit** (stdout), one JSON value per line:

| line | effect |
|---|---|
| `{"title":…}` | append an item |
| `{"items":[…]}` | replace all of this provider's items |
| `{"clear":true}` | remove all of this provider's items |
| `{"placeholder":"…"}`, `{"prompt":"…"}` | shown while this provider is routed |
| `{"activations":true}` | send activations of my items to me instead of running/printing them |
| `{"set_query":"…"}` | navigate (only while this provider is the active one) |
| `{"scope":{"match":"…","label":"…"}}` | queries starting with `match` are a drilled-in view: the text hides behind a pill labelled `label`, doit matches the rest, backspace on the pill leaves it; `null` ends it |
| `{"layout":{"columns":N,"aspect":1.5}}` | show my items as a grid: N columns or `"auto"`, icons `aspect` times as tall as wide (posters: 1.5); `{"layout":null}` for a list |
| `{"live":true}` | I filter my items myself |
| `{"password":true}` | what's typed for me is a password: shown as dots, and dropped when `false` ends it. `$DOIT_FEATURES` contains `password` if doit can do this |
| `{"message":"…"}` | a line in the footer while I'm active; `null` clears it |
| anything else | a plain item with that title |

With `activations`, choosing an item sends the provider
`{"activate":{"id":"…","action":"…"|null},"query":"…"}`. Then doit either stays
open (`keep_open`), so the provider can re-send fresh items, or closes. On close
doit shuts the provider's stdin and gives it up to 2 s to finish, so a provider
can do the work over a connection it already holds, with no shell command per
item.

Static providers can just print items and exit. Live providers set
`live = true`, which makes doit show their items unfiltered so the provider
does the matching.

Examples in [`providers/`](../providers): `calc` (live), `windows` (live, Alt+Tab), `power`,
`emoji`, `melody`, `popcorn`, `stash`, `jot`, `bahn`, `weather`, `mirror`, `sinker`
and `cotp`.

### Plugins: turning modes on

A provider can describe itself, and then it needs no `[[provider]]` block.
One line near the top of the file (any comment-`#` language) does it:

```sh
# doit-plugin = { description = "Calculator", prefix = "=", live = true, icon = "accessories-calculator", default = true }
```

`name` (defaults to the file name), `description`, `prefix`, `live`, `icon`
(for the `?` list) and `default` (on until turned off) are all optional. doit
looks for them in `~/.config/doit/providers` (yours win) and
`/usr/lib/doit/providers`.

Type `?` to see them all, with their triggers. Enter on a mode opens it (← goes
back to the list); Enter on one that's off turns it on and opens it; Tab on
one that's on offers *Turn off*. The choice is kept in
`~/.config/doit/plugins.toml`, which doit writes. It applies to `[[provider]]`
blocks as well, so those can be turned off without deleting them. From a
shell: `doit --plugins`, `doit --enable weather`, `doit --disable power`.
`help_prefix` in config.toml moves `?`; `""` turns it off.

### mirror

Mirrors a screen onto an external monitor with
[wl-mirror](https://github.com/Ferdi265/wl-mirror). Prefix `mi `:

- **Each external monitor** is a row: Enter shows the laptop panel on it,
  fullscreen (without a panel, the focused screen). **Tab** mirrors another
  screen instead.
- **Stop mirroring** is the first row while wl-mirror runs. Starting another
  mirror replaces the running one.
- A monitor that's connected but turned off can be **turned on** from here
  (niri and sway).

Outputs come from niri, sway or Hyprland over their IPC, otherwise from
`wlr-randr`.

### sinker

Moves an app's audio to another output. Prefix `a `, or `sinker --launch`:

- **The apps with audio** are listed, the focused window's first. **Enter**
  picks an output for one, **Tab** moves it to one directly. *All streams*
  moves everything.
- **On an output,** Enter moves the audio there. **Tab** also makes it the
  default, or hides it.
- **Hidden outputs:** *Show or hide sinks*, the last row, picks which ones are
  offered. When only one other output is left to move to, Enter moves there
  without asking.

`sinker --launch --focused` goes straight to the outputs for the focused
window's app, `--all` to those for every app; with one other output to move to,
both move right away without opening doit, so the key works as a toggle.
`--sinks` opens the list of outputs to show or hide.

```kdl
binds {
    Mod+F11       { spawn "/usr/lib/doit/providers/sinker" "--launch"; }
    Mod+Shift+F11 { spawn "/usr/lib/doit/providers/sinker" "--launch" "--all"; }
}
```

The focused window comes from niri, Umbriel, sway or Hyprland. With other
compositors everything but `--focused` works the same. It needs `pactl`, with
PipeWire or PulseAudio. Hidden outputs are kept in
`~/.local/share/doit/sinker.json`.

### cotp

One-time passwords from your [cotp](https://github.com/replydev/cotp) vault.
Prefix `o `, or `cotp --launch` by its path:

- **Each account** is a row with its current code. **Enter** copies the code,
  **Tab** types it into the window you came from (with `wtype`). With `--type`
  in `exec` it's the other way round.
- **The bar** shows how much of the 30 seconds is left. cotp doesn't tell an
  account's period, so for one with another period only the code is right.
- **Unlocking:** the first time, type the vault password (it shows as dots) and
  press Enter. It's kept in the kernel's keyring, never on disk, until the mode
  hasn't been opened for ten minutes. `--remember MINUTES` changes that,
  `--remember 0` asks every time. *Lock the vault* (Tab) forgets it right away.

It only reads codes: add and edit accounts in cotp. An HOTP account's code
stays the same until you advance its counter there. Remembering the password
needs `keyctl` from keyutils. A vault elsewhere is found through
`$COTP_DB_PATH`, which has to be in the compositor's environment when doit is
launched from it.

### windows

A window switcher for niri, Umbriel, sway and Hyprland. It follows the compositor's IPC event
stream, so the list updates live while open, and acts over the socket without
spawning anything.

- **Order:** windows in most-recently-used order, with app names and icons
  resolved from desktop entries, plus workspace and output, floating and
  urgent. sway keeps the focus order per workspace only, so there the current
  workspace's windows come first, then those of the one before it. Hyprland
  doesn't say which windows are urgent.
- **Alt+Tab:** `windows --switcher`. Hold Alt and tap Tab to cycle;
  release Alt to switch. A quick tap jumps straight back to the previous
  window. Hold without cycling for a moment, then let go: the switcher stays
  open so you can type to filter, and Enter switches. Bind `--switcher prev`
  to Alt+Shift+Tab.
- **Enter** focuses. **Tab** (or → in switcher mode) offers *Close* (stays
  open), *Bring to this workspace*, *Float/Tile*, *Fullscreen*, and *Move to*
  any other workspace or output.

```kdl
binds {
    Alt+Tab       { spawn "~/.config/doit/providers/windows" "--switcher"; }
    Alt+Shift+Tab { spawn "~/.config/doit/providers/windows" "--switcher" "prev"; }
}
```

In Umbriel's config:

```toml
"Alt+Tab" = "spawn ~/.config/doit/providers/windows --switcher"
"Alt+Shift+Tab" = "spawn ~/.config/doit/providers/windows --switcher prev"
```

In sway's:

```
bindsym Mod1+Tab exec ~/.config/doit/providers/windows --switcher
bindsym Mod1+Shift+Tab exec ~/.config/doit/providers/windows --switcher prev
```

In Hyprland's:

```lua
hl.bind("ALT + Tab", hl.dsp.exec_cmd("~/.config/doit/providers/windows --switcher"))
hl.bind("ALT + SHIFT + Tab", hl.dsp.exec_cmd("~/.config/doit/providers/windows --switcher prev"))
```

### emoji

Every emoji from Unicode's list, with CLDR's names and keywords, so `ok` finds
👍 and `party` finds 🎉. Prefix `:`, or `emoji --launch`:

- **Enter** types it into the window you came from (with `wtype`; without it,
  or with `--copy`, Enter copies). **Tab** copies, and lists the skin tones.
- **Several at once:** separate words with ` :`. `:smile :tada :rock` turns the
  first words into their best match (😀🎉), and each row offers a different
  last one. Enter types the whole sequence.
- **Your language:** names and keywords follow `$LANG`, or
  `--lang de,fr` in `exec`. English keywords always match too.

The data is downloaded once (about 3 MB) to `~/.cache/doit/emoji` and checked
again every two months.

### popcorn

Movies and shows from a [Cinnamon/Popcorn](https://github.com/carnager/cinnamon)
server, as a poster grid. Prefix `v `, or `popcorn --launch` for a wide window.

- **Continue watching** comes first, with progress bars, then shows with new
  episodes, your watchlist and recent additions, then the whole library.
  Typing searches all of it locally (titles, original titles, year, genre,
  director).
- **Enter** resumes a movie or episode. On a show, it opens the episodes, with
  *Up next* pinned on top.
- **Tab** offers *Play from start*, *Play trailer*, *Play on* each registered
  TV, *Mark watched/unwatched* and the watchlist.
- **Playback** runs in mpv and reports progress to the server the way
  `popcorn-mpv` does, so resume points and watched state match the TV and phone
  apps.

Credentials live in `~/.config/doit/popcorn.toml` (`server`, `username`,
`password`; keep it `chmod 600`). The library is cached, so the grid shows up
instantly and refreshes in the background.

### stash

Performers and scenes from a [Stash](https://github.com/stashapp/stash) or
Waterfall server.
Prefix `s `, or `stash --launch` for a wide window.

- **The grid** has the performers with a folder, with *Favorite scenes* as its
  first tile. Typing searches names, and aliases in Stash.
- **Enter** shuffle plays all scenes of a performer, or all your favorites, in
  mpv.
- **Tab** lists the scenes instead, newest first. Enter plays one and goes on
  with those after it, <kbd>←</kbd> goes back.

`stash --shuffle favorites` does that without opening doit, for a keybind:

```kdl
binds {
    Mod+F12 { spawn "/usr/lib/doit/providers/stash" "--shuffle" "favorites"; }
}
```

The mode only reads: it changes nothing on the server, and plays aren't counted
there. The server goes into `~/.config/doit/stash.toml`. For Waterfall:

```toml
type = "waterfall"
server = "http://localhost:8110"
```

For Stash, and then keep the file `chmod 600`:

```toml
server = "http://localhost:9999"
api_key = "…"                   # Settings → Security, if Stash has a login
performer_tag = "Has Folder"    # these two are the defaults
favorite_tag = "Favorite"
```

Stash has no favorites for scenes and doesn't know about folders, so there it
goes by these tags.

### melody

A front end for [Melody](https://github.com/carnager/melody) that talks to
`melodyd` over its own protocol. Prefix `m `:

Open `m ` for live progress, cover art, rating, favorite status and the
selected speaker. **Enter** on the current track pauses or resumes playback.
**Tab** offers next, previous, favorite, stop and ratings. Use `vol 40` to
set the volume or `speakers` to switch outputs.

Search by artist, album or track. Exact titles and artist–title pairs rank
above partial matches. **Enter** plays a search result immediately. For a
track, playback starts there and continues through its album. On an album,
**Tab → Show tracks** opens the tracklist.

Choose a row on the home screen to browse. Type to filter within a view
when its name appears in the pill. **←** goes back from an untouched view
or from the start of the input (first column in a grid).

- **Artists** open a cover grid, also available via `artist:NAME`. Select
  *Shuffle* or open an album. **Tab → Play album** plays it directly.
- **Queue** and **Up Next** show the current order. **Enter** plays a track
  now. **Tab** moves or removes it. Queue edits apply to playback and leave
  the saved playlist file alone. Use **Tab → Add to queue** or **Add to Up
  Next** on search results to keep adding music without closing doit.
- **Playlists** lists saved, working and dynamic playlists. Open one to
  play from a particular track, or use **Tab** to play the whole list.
  Dynamic playlists based on library rules preview a selection. Last.fm
  playlists play directly.
- **Discover** offers recently added albums, the last 100 distinct tracks
  played, albums rated at least four stars, favorites and a random cover
  grid. *Pick again* refreshes the random selection.
- **Ratings** use half-star steps. The *Rate album…* and *Rate track…*
  actions return to the previous view. `rate 4.5` and `rate album 4`
  rate what's playing. `rate 0` clears the track rating.

You can also type `queue`, `up next`, `playlists`, `discover`, `new`,
`history`, `rated`, `favorites` or `surprise` directly.

It uses the same engine as `melody-cli`: `$MELODY_SERVER` and
`$MELODY_PASSWORD_FILE`, or `--server`, `--local` and `--password-file`. When
doit is launched from the compositor, those variables have to be in the
compositor's environment.

### jot

Notes and todos from a [Jot](https://github.com/carnager/jot) server. Prefix
`j `, or `jot --launch`:

- **type to capture:** the first row adds what you typed, read the way Jot
  reads it: `Dentist tomorrow 10am #health`, `Gym every mon and thu 7am`,
  `Zahnarzt morgen um 10`, `Shopping: milk, eggs, bread`, a trailing ` !` pins.
  What it found among your notes is listed below. *Add it word for word* (Tab)
  skips the parsing; *Add and keep going* stays open.
- **empty query:** your day. Overdue, today and the next week, then pinned
  notes and the rest. A date alone (`tomorrow`, `fri`) shows that day, and
  `#label` shows a label, completing as you type.
- **Enter** completes a task (a repeating one moves to its next date, as Jot
  does) and stays open for the next one. A checklist opens in place: Enter
  ticks, typing adds a check, ← goes back. A note opens in Jot.
- **Tab:** snooze an hour (once it's due), tomorrow, next week, *Change the
  date…* (type it the same way: `fri 18:00`, `every mon`), pin, archive,
  trash, copy, open in Jot. The last change can be undone from the top row.

`~/.config/doit/jot.toml` holds `server = "https://…"` (and, optionally,
`username`). The first time, it asks you to sign in and keeps only the token.
Everything is cached (mode 600) under `~/.cache/doit/jot`, so it opens
instantly and captures offline. Changes reach the server as soon as it
answers, and changes made elsewhere show up while it's open.

### bahn

Train connections and departures from the open
[Transitous](https://transitous.org) API. Prefix `b `:

- **empty query:** bookmarked routes with their next connection, then favorite
  stations with their next departures.
- **a station:** Enter picks it as the start, then type the destination. Or
  type it all at once: `Köln > Berlin morgen 8`.
- **connections:** type a time to move the search (`18:30`, `morgen 8`,
  `fr 18:00`, `24.12. 9`). Enter shows the legs, platforms and changes.
- **Tab:** add or remove a favorite, bookmark or reverse a route, see
  departures, copy a trip, or open it on bahn.de for prices and booking.

Delays and platform changes appear where Transitous has live data, which is not
every train. Favorites and bookmarks are kept in `~/.local/share/doit/bahn.json`.

### weather

Forecasts from the open [Open-Meteo](https://open-meteo.com) API, no key
needed. Prefix `wx `:

- **empty query:** favorite places with the temperature right now, the
  conditions and today's high and low.
- **a place:** search in your language; Enter shows its forecast: now, the next
  hours, then ten days with rain, wind, UV and daylight. Enter on a day shows
  it hour by hour.
- **Tab:** add or remove a favorite, copy the forecast, or open the place on
  Windy for radar and maps.

`weather --imperial` switches to °F, mph and inches. Favorites are kept in
`~/.local/share/doit/weather.json`.

## Configuration

`~/.config/doit/config.toml`. See [`config.example.toml`](../config.example.toml).

```toml
theme = "midnight"
modes = ["apps"]
help_prefix = "?"

[[provider]]
name = "calc"
exec = "calc"
prefix = "="
live = true
```

### Themes

The default, `theme = "auto"`, follows the desktop's light/dark preference
(`theme_light` / `theme_dark`, `daylight` and `midnight` unless set).
Built-ins can be extended or replaced. Drop `~/.config/doit/themes/NAME.toml`
and set `theme = "NAME"`, or tweak a few keys inline:

```toml
[theme]
name = "nord"          # base theme
radius = 24
position = "top"       # or "center"
colors.accent = "#ff8fab"
```

`doit --dump-theme` prints every key with its current value.

## Status

Young but usable. An idea for later: dynamic window height for short lists.
