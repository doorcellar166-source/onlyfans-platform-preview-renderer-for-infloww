# Wrap Renderer: wiring map

Use this before replacing or hooking into any piece. Every function lists who calls it and what it depends on, so you can find everything a change might break.

## Repo layout and builds

All app code lives in `WrapRenderer/`, one copy for both platforms. `release.sh` builds the two downloads from it:

- **WrapRenderer-Windows.zip:** everything except the Mac-only files (`overlay_mac.py`, `Start Wrap Renderer (Mac).command`).
- **WrapRenderer-Mac.zip:** everything except the Windows-only files (`overlay_win.py`, `Start Wrap Renderer.bat`).

The platform lists are `WIN_ONLY` / `MAC_ONLY` near the top of `release.sh`; a new platform-only file must be added there. `./release.sh --dry-run 1.3.0` builds both zips locally without publishing. This file and the repo's top-level README are not shipped.

## Files (in `WrapRenderer/`)

| File | Role | Used by |
|---|---|---|
| `Start Wrap Renderer.bat` | Finds or installs Python, makes the desktop shortcut, launches `wrap_renderer.py` with pythonw | user double-click |
| `Start Wrap Renderer (Mac).command` | Finds Python 3, creates a venv with PyObjC in `~/Library/Application Support/WrapRenderer/venv`, makes `~/Desktop/Wrap Renderer.app` (osacompile; **hard-codes this folder's path**), launches | user double-click |
| `wrap_renderer.py` | Shared core: localhost server, browser app window, App lifecycle, `NullOverlay` for Linux/tests. Picks the backend by OS | both launchers and shortcuts |
| `wr_common.py` | Constants (geometry, colours, `HOTKEYS` table, `APP_NAME`), data dir, wrap-line storage | `wrap_renderer.py`, `overlay_win.py`, `overlay_mac.py` |
| `overlay_win.py` | Windows backend: Win32 overlay, tray, `RegisterHotKey`, `FindWindowW` focus, mutex | `wrap_renderer.py` (when `IS_WIN`) |
| `overlay_mac.py` | macOS backend: NSWindow overlay, NSStatusItem menu, Carbon `RegisterEventHotKey`, NSRunningApplication focus, flock single-instance | `wrap_renderer.py` (when `IS_MAC`) |
| `renderer.html` | Editor, paste/copy, previews, calibration UI (also works standalone in a browser) | served at `/` by `make_handler()` (`STATIC` map) |
| `roboto.css` | Roboto 400/700 normal + italic (message text) and Manrope 400–700 (app chrome, one variable woff2, latin subset) as data-URI woff2 | `<link>` in `renderer.html`; served via `STATIC` |
| `data_dir()/settings.json` (Win `%APPDATA%\WrapRenderer`, Mac `~/Library/Application Support/WrapRenderer`) | Calibration, toggles, learned class names, last draft | `POST/GET /api/settings` ← `saveSettings()` / `loadSettings()` in JS |
| `data_dir()/running.json` | Port + token of the running copy | `App.serve` writes; `signal_running_instance` reads (second launch → `/api/open`); `App.quit` deletes |
| `data_dir()/window-profile/` | Separate Edge profile for the app window | `App.open_window` |
| Wrap line: Win `HKCU\Software\wrapoverlay\wrap` (DWORD, **shared with wrap_overlay.exe**); Mac `data_dir()/wrap.json` | 1920-ref px | `load_wrap_ref`, `save_wrap_ref`, `clear_wrap` in `wr_common.py` |
| `data_dir()/overlay.json` | Calibrated guide box: left text edge, top, bottom (1920-ref px) | `load_box`, `save_box`, `clear_box` in `wr_common.py`; written by calibration and `set_box`, deleted by reset |

## Calibration constants (change these together)

| Constant | Where | Also referenced by |
|---|---|---|
| Overlay **defaults** left 615 / wrap 957 / top 720 / bottom 950 (1920×1080 ref). Calibration overrides them (`overlay.json` + the wrap value) | `GUIDE_*_REF`, `BOX_DEFAULT` in `wr_common.py` | `OVERLAY_LEFT_REF`, `OVERLAY_WRAP_DEFAULT_REF` in `renderer.html` (default Infloww width = 342) |
| PC guide: same left edge and vertical span as the Infloww guides; text width 390 (1920×1080 ref), absolute, not derived from the Infloww wrap. `pcLeft`/`GUIDE_PC_LEFT_REF` are now unused by the overlay | `GUIDE_PC_WIDTH_DEFAULT` in `wrap_renderer.py` / `wr_common.py` | `PC_WIDTH_DEFAULT` in `renderer.html` (`S.pcWidth`, pushed by `pushPcToHost()`) |
| Font sizes per level, per platform (not editable in the app: the Calibration drawer only positions the overlay and sets widths) | `DEFAULTS.sizes` in `renderer.html` | `applyPaneVars()` (CSS vars `--xs…--xl`), `nearestLevel()` (paste mapping uses the **infloww** table), `resolveStyle()` (`<font size>`), `exportHTML()` (inline `font-size`) |
| Measured/placeholder flags | `DEFAULTS.measured` | Records which sizes were measured; no longer shown. Always reset from DEFAULTS on load |
| Colours | Previews: CSS vars on `.shot.dark` / `.shot.light` (plus `#infShot.light`), switched by `S.paneTheme`. Editor, border previews and toolbar swatches: `--edBg/--edDef/--edGrey/--edBlue` on `:root` and `html[data-theme=light]`. Export: `PALETTE.infloww` | `exportHTML()` uses `PALETTE.infloww` only, so copied output is the same in every theme and appearance |
| Phone text width = `deviceW × (device pct or bubblePct)% − 2 × bubblePad` | `mobileTextWidth()` | `applyPaneVars()`, `pushRatioToHost()` → overlay mobile line |
| Line height 24px | `DEFAULTS.lineHeight` | `applyPaneVars()` |
| Hotkey ids/keys (Win VK + Mac keycode; id 7 = Ctrl+Shift+F12, PC guides) | `HOTKEYS` in `wr_common.py` | `overlay_win.Overlay.run()` + `_proc()`; `overlay_mac.Overlay._register_hotkeys()` + `_hotkey()`; tray/menu labels in both; `PANES[].hotkey` in `renderer.html` (eye-button tooltips); README |

## renderer.html functions

| Function | Called by | Depends on |
|---|---|---|
| `walk(root,{collapse,learn})` | `syncFromDom`, `indexAt`, `doPaste` (pasted HTML), tests | `resolveStyle`, `BLOCK`, `SKIP`, `pick` |
| `resolveStyle(el,inh,learn)` | `walk` | `classToken`, `classifyColor`, `toPx`, `nearestLevel`, `S.sizes.infloww` |
| `classToken(tok)` | `resolveStyle` | `SIZE_CTX`, `SIZE_WORDS`. **Edit this to map Infloww's real class names** |
| `classifyColor(str)` | `resolveStyle` | `parseColor` (canvas normaliser) |
| `runsHTML(arr)` / `spanFor` | `renderEditor`, `renderPane` | `same`, `esc` |
| `exportHTML(arr)` | `copyAll`, `exportSelection` (Ctrl+C / Ctrl+X) | `S.exportBreaks`, `S.exportInlineStyles`, `S.learned`, `PALETTE.infloww`, `S.sizes.infloww` |
| `renderEditor()` | `modelReplace`, `applyFormat`, `restore`, input normaliser, boot | `runsHTML` |
| `getSel()` / `setSel()` / `indexAt()` / `pointAt()` | every model op, `updateToolbar`, selectionchange | `walk` (counting must match the model) |
| `modelReplace` / `modelInsertText` | `beforeinput` (Enter, pending-style typing), `doPaste`, cut | `renderEditor`, `setSel`, `refresh` |
| `applyFormat(key,val)` | toolbar buttons, Ctrl+B/I, `beforeinput` format* | `pending`, `styleAt`, `pushHistory` |
| `pushHistory` / `undo` / `redo` | `beforeinput`, keydown Ctrl+Z/Y, model ops | `snap`, `restore` |
| `doPaste(html,text)` | editor `paste` event, `pasteButton` | `walk(collapse:true)`, `S.learned` |
| `restoreCopiedSpaces(doc)` | `doPaste` | Turns Chrome's bare `<span>&nbsp;</span>` copy marker back into a plain space; other NBSPs stay |
| `#mobOS` segment (iPhone / Android, in the Mobile card header) | user | Switches `S.device` between `android` and `S.lastIphone`; `applyPaneVars()` sets `.ios` / `.android` on `#mobTxt`, which set measured symbol widths, and marks the active segment button |
| `applyPaneVars()` | boot, calibration change, `hostState` (width change), `showPane`, `#mobOS` | `applyUiTheme`, `S`, `mobileTextWidth`, `deviceWidth`, `updatePaneChrome` (which ends in `layoutPreviews`), `pushRatioToHost`, `pushPcToHost`. Sets sizes, text-box widths and the phone's `--dw` |
| `applyUiTheme()` | `applyPaneVars`, `#btnTheme` (top bar, toggles `UI_THEMES` Dark / Light) | `S.uiTheme` → `html[data-theme]`; anything else (the old `blue`) becomes `dark`. CSS `html[data-theme=light]` overrides the palette tokens. The `#btnTheme` click also sets all three `S.paneTheme` values to the app theme |
| `PANES` (const) | `doRefresh`, `updatePaneChrome`, `layoutPreviews`, `buildPaneHeads`, `updateEyes`, `hostState`, `loadSettings` | Pane order, display name, overlay hotkey and element ids: `card`, `shot`, `strip`, `eye` (`#pgInf/#pgPC/#pgMob`), `tbtn` (appearance), `hbtn` (hide), `g` (prefix of the ruler and guide ids), `txt` |
| `doRefresh()` (via `refresh()` rAF) | any model or settings change | `PANES`, `S.panes`, `splitLines`, `renderPane`, `visualLines`, `layoutPreviews`; calls `saveSettingsSoon`. Compares **visible panes only**: hidden panes are `display:none` and can't be measured. A line whose row count differs gets `.diff` (amber icon flag via `.ln.diff::after`, no numbers) and a tooltip |
| `visualLines(div)` | `doRefresh` | `Range.getClientRects`. Only compares rects with each other, so the preview's `transform:scale` does not change the count |
| `makeHttpHost(token)` | `boot()` (token from `?t=`) | `/api/*` endpoints in `make_handler` |
| `pollHost()` (every 400ms) | `boot()` | `host.get_state`, calls `hostState` on change. Drops a reply if `_hostSeq` moved while it was in flight (an overlay toggle happened). On failure: `_hostDown`, pill "Desktop app not running" |
| `window.hostState(st)` | `pollHost`, `setOverlay` (toggle result), boot | `setStatus` (pill: "Overlay on", or "Needs attention" with the old-copy / hotkey-clash text as tooltip), forces `S.previewGuides[key]` on for every overlay that is on, `syncInflowwFromHost`, then `applyPaneVars` (width changed) or `updatePaneChrome` |
| `pushRatioToHost()` | `applyPaneVars` | `host.set_mobile_ratio` |
| `pushPcToHost()` | `applyPaneVars` | `host.set_pc(left,width)` → `POST /api/pc` → `Overlay.set_pc` |
| `saveSettings` / `loadSettings` | `saveSettingsSoon`, boot | `host.save_settings/load_settings`, or localStorage in browser mode |

## Python functions

Both `overlay_win.Overlay` and `overlay_mac.Overlay` (and `NullOverlay`) implement the same interface: `start, ready, state, toggle, set_ratio, set_pc, nudge, reset_wrap, balloon, stop, run_main_loop, focus_window, close_window`. Each module also has `set_dpi_aware, acquire_single_instance, notify`. `set_pc(left,width)` is implemented by both `overlay_win` and `overlay_mac` (the NullOverlay stub stores it). **Change one, change all three.**

| Function | Called by | Depends on |
|---|---|---|
| `overlay_win.Overlay.run()` | its `start()` (thread) in `main()` | Win32 bindings, `HOTKEYS`, `load_wrap_ref` |
| `overlay_mac.Overlay.start()` | `main()` on the main thread | AppKit, Carbon, `HOTKEYS`, `load_wrap_ref` |
| `overlay_mac.GuideView.drawRect_` / `MenuTarget.*` / `_hotkey_handler` | Cocoa / Carbon | module global `_OVERLAY` |
| `Overlay._proc()` | Windows (WNDPROC) | `_paint`, `_menu`, `_refresh`, `_quit`, `on_open` |
| `Overlay._paint()` | `WM_PAINT` | `GUIDE_*`, `mobile_ratio`, `pc_left_ref`/`pc_width_ref`, brushes (red/cyan/green) |
| `Overlay.toggle/nudge/reset_wrap/set_ratio/set_pc/set_box/calibrate/balloon/stop` | `/api/*` handlers, `App._watch`, `App.quit`, `main()` | post `WM_APP_*` to the overlay thread (thread-safe). `reset_wrap` resets the whole box |
| Calibration (`_cal_start/_cal_click/_cal_end`, both backends) | `calibrate()` ← `/api/calibrate` (page's **Set position on screen**), tray/menu-bar "Set overlay position…" | Win: a full-screen alpha-1 window (`cap_hwnd`) takes the clicks, the click-through overlay draws crosshair, box and banner at alpha 255, Esc is a temporary global hotkey (`HOTKEY_ESC`), the renderer window is minimised (`FindWindowW(APP_NAME)`). Mac: `CaptureWindow`/`CaptureView` take the clicks and draw; the browser app is hidden. Click 1 = top-left of the text, click 2 = wrap point at the bottom; the result turns the Infloww guides on |
| `Overlay.state()` | `/api/state`, `/api/toggle`, `/api/nudge`, `/api/reset`, `/api/box` | lock. `box` = `{left, top, bottom, wrap}` in screen px (Mac: points); `dpiScale` = screen px per CSS px (Win `GetDpiForSystem()/96`, Mac 1); `calibrating`. The page sets the Infloww width to `(wrap-left)/dpiScale` (`syncInflowwFromHost`) |
| `make_handler(app)` → `/api/state, toggle, ratio, pc, box, calibrate, nudge, reset, settings, open` | page via `makeHttpHost`; `/api/open` from `signal_running_instance` | `X-Token` must equal `App.token` |
| `App.open_window` | `main()`, tray/menu-bar Open, Ctrl+Shift+F6, `/api/open` | `find_browser`, `overlay.focus_window` (Win: `FindWindowW(APP_NAME)`, so **page `<title>` must stay "Wrap Renderer"**; Mac: activate the browser pid if `window_open()`) |
| `App.window_open` | `open_window` | `last_poll` (set by `/api/state`, reset by the page's `pagehide` beacon to `/api/closed`) |
| `App._watch` | `open_window` | shows the "still in tray" balloon when the window closes |
| `App.quit` | tray Quit, Ctrl+Shift+F8 | closes the window, `Overlay.stop`, deletes `running.json` |

## Centre button

Toolbar `#tbCentre` ("Centre"), Ctrl+E per line, Shift+click or Ctrl+Shift+E as a block. Code block "CENTRE BUTTON" in `renderer.html`, just above `/* ---- editor events ---- */`.

| Function / const | Called by | Depends on |
|---|---|---|
| `centreSelection(block)` | `#tbCentre` onclick (`buildToolbar`), editor keydown Ctrl+E | `getSel`, `syncFromDom`, `pushHistory`, `renderEditor`, `setSel`, `refresh`, `toast`, `centreOneLine`, `centrePad`, `centreMeasure`, `centreWidth` |
| `centreOneLine(line,a,b)` | `centreSelection` (per-line mode) | Rules: strips `CENTRE_PAD_CHARS` around the selection; text on both sides → keeps the old padding total, split evenly; text before only → centred between it and the right edge; alone → centred in the line |
| `centrePad(target,lineLv,st)` | `centreOneLine`, `centreSelection` (block) | `centreUnitWidths`; writes U+200E+space units at the line's size, fine-tuned with up to 3 units of each smaller size (never larger than the line) |
| `centreMeasure(arr)` / `centreUnitWidths(st)` / `centreBox()` | the functions above | Off-screen div copying `#mobTxt`'s classes (`.ios`/`.android` symbol fonts) and `S.sizes.mobile`; `runsHTML`, `LEVELS` |
| `centreWidth()` | `centreOneLine`, `centreSelection` | `mobileTextWidth()` |
| `CENTRE_TARGET` = `'mobile'`, `CENTRE_PAD_CHARS` | the functions above | — |

- **Mobile/PC compromise later:** replace `centreWidth()` and `centreMeasure()` (and the box in `centreBox()`) so they measure the panes you want and return a combined figure. The rest stays as is.
- **New padding character:** add it to `CENTRE_PAD_CHARS` so old padding of that kind gets stripped. The unit it *writes* is the `'\u200e '` string in `centrePad` and `centreUnitWidths`.
- The padding relies on `exportHTML()` writing a single space between two non-space characters as a plain space. If that run logic changes, check that the U+200E+space pattern still survives the Infloww paste.
- External scripts may load this file and read its globals. The centre globals all start with `centre`, so renaming them does not affect anything outside this feature.

## Symbols panel

Toolbar `#tbSym` ("Symbols") opens `#symPanel`, docked between `#tb` and `#edWrap` (drag its bottom-right corner to resize). Code block "SYMBOLS PANEL" in `renderer.html`, just above the TOOLBAR block. Started from `boot()` → `initSymbols()` after `loadSettings()`. The Borders tab has two collections: **My borders** (the user's saved blocks) and **Defaults** (built-in frames and dividers). The Symbols tab starts with **★ Favorites**. `#symSave`, under the tabs, saves the editor selection: a favorite symbol or a border, depending on the open tab.

A favorite or saved border can have one category (`cat`). It shows in that category as well as in Favorites / My borders. The user's own categories are not stored separately: they exist while an item uses them.

| Function / const | Called by | Depends on |
|---|---|---|
| `SYM_CATS` | `symCats` | `[name, [symbols]]` scraped from aestheticsymbols.me (17 categories, 795 symbols, site order; HTML whitespace collapsed to one space) |
| `DEFAULT_BORDERS` | `renderBorders`, panel click | Built-in borders listed under **Defaults**. `wrap:[before, after]` goes around the selection; `text` is a plain block |
| `initSymbols()` | `boot` | Wires all panel events (delegated on `#symPanel` / `#symMain`), drops invalid `S.borders` / `S.symFavs` |
| `symOpen(on, fromKeyboard)` | `#tbSym`, `#symClose`, Esc in the panel | `renderSymPanel` |
| `renderSymPanel()` / `renderSymGrid(cat)` / `renderBorders(cat)` | open, tab/category change, save/delete/import | `symCats`, `runsHTML` (saved-border previews), `esc` |
| `symCats()` / `bdCats()` / `renderSymCats()` | `renderSymPanel`, `toggleFav` | Build and draw the category list; `renderSymCats` returns the open category |
| `toggleFav(text)` / `syncStars()` | tile star, F key on a tile | `S.symFavs`. The grid is not redrawn, so a second click restores a removed favorite with its category (`favRemoved`) |
| `saveSymbol()` | `#symSave` on the Symbols tab | Selection as plain text, one line only; opens Favorites |
| `catSelect` / `setCat` / `newCat` / `cleanCat` | category picker in Favorites and on border cards | `cleanCat` reuses names that differ only in case and refuses the built-in collection names |
| `symTarget()` | every insert | `getSel` or `lastEdSel` (focus may be in the panel), `setSel` |
| `insertSymbol(text)` | grid click | `modelInsertText` (caret style, no Unicode-font conversion); adds to `S.symRecent` |
| `insertStyled(arr)` | saved-border click | `pushHistory`, `modelReplace` (keeps the saved sizes/colours) |
| `insertWrap(before, after)` | Defaults wrap borders | `textToChars` in the caret style without bold/italic; a rule ending/starting with a line break is given its own line |
| `saveBorder()` | `#symSave` on the Borders tab | `S.borders`, `saveSettingsSoon` |
| `exportBorders()` / `importBorders(file)` / `validBorder(x)` / `validFav(x)` | My borders bar | `S.borders` and `S.symFavs`; files from older versions (borders only) still import |

- **Stored in settings** (`S`, so the desktop host's settings file or localStorage): `symRecent` (24 max), `symCat`, `bdCat`, `symFavs: [{t, cat?}]`, `borders: [{name, chars:[{t,s,c,b,i}], cat?}]`. Calibration reset keeps `borders`, `symFavs` and `symRecent`.
- **Keyboard:** tabs use Left/Right; the category list and the grid are one Tab stop each (roving `tabindex`), Up/Down in categories, arrows/Home/End in the grid; Esc closes and returns focus. Mouse clicks inside the panel `preventDefault` on mousedown so the editor keeps its cursor.
- **New symbol category:** add a `[name, [...]]` entry to `SYM_CATS`. **New default border:** add to `DEFAULT_BORDERS`.

## UI redesign (added 2026-12-13)

Dark and Light app themes, one row of card headers, per-preview appearance, 3-state eye, hide strips, scale to fit, rulers. The approved mockups were `v4ray-final` (dark) and `v4ray-light`.

**State (`S`)**

| Key | Meaning |
|---|---|
| `uiTheme` | `dark` \| `light`. A saved `blue` is migrated to `dark` in `loadSettings` |
| `paneTheme` `{infloww, pc, mobile}` | Each preview's appearance, `dark` \| `light`. The app-theme button sets all three; each card's half-circle button overrides its own. Replaces `mobileTheme`, which `loadSettings` migrates into `paneTheme.mobile` and deletes. Kept by calibration reset |
| `previewGuides[key]` | Guide lines inside the preview (eye states 1 and 2; Alt+1 / Alt+3 / Alt+2) |
| `panes[key]` | `false` = card hidden (`display:none`) and its `.strip` button shown |

**Markup**

- Top bar: `.brand`, the status pill `#status` (`data-state` = `on` \| `file` \| `warn`, text in `#hostNote`, full sentence in its tooltip), `#updBtn` (hidden; another branch's `showUpdate()` fills it), `#btnCal`, `#btnTheme`. Setting `#hostNote` to class `err` directly also turns the dot amber.
- Each preview: `section.card` → `header.chead` → `.shotWrap` (scaled size, rounded clip) → `.shot.dark|.light` (true-size stage, `transform:scale(--z)`) → `.ruler`, `.pvBody` (bubble, `.txtbox`, `.txt`), three `.gd` guide lines. After each card comes its `button.strip`.
- Appearance changes colours only (`.shot.dark` / `.shot.light` variables). Sizes, widths, padding and line heights are shared, so wrapping is identical. The phone frame border (`--pb`) differs, but it is outside the text-width maths (`--dw` is the screen width).

**Functions**

| Function / const | Called by | Depends on |
|---|---|---|
| `setStatus(state, text, tip)` | `hostState`, `pollHost`, `initHostButtons` | `#status`, `#hostNote` |
| `ICON`, `buildPaneHeads()` | `bindUi` (once) | Adds the appearance (`#ptInf/#ptPC/#ptMob`), eye (`#pgInf/#pgPC/#pgMob`) and hide (`#phInf/#phPC/#phMob`) buttons to each card's `.tools` and wires them and the strips |
| `showPane(key, on)` | hide buttons, strips | `S.panes`, `applyPaneVars`, `refresh` |
| `updatePaneChrome()` | `applyPaneVars`, `hostState`, `setPreviewGuides`, appearance and theme buttons | `S.paneTheme`, `S.previewGuides`, `S.panes`; `updateEyes`, `layoutPreviews` |
| `hostUp()` / `overlayOn(key)` / `eyeState(key)` | eye logic | `host`, `_hostDown`, `hostState[key]`, `S.previewGuides`. State 1 = preview guides only, 2 = preview guides + on-screen overlay, 3 = both off |
| `updateEyes()` | `updatePaneChrome`, `pollHost` (host lost / back) | Icon, on-dot, tooltip (with `PANES[].hotkey`) |
| `cycleEye(key)` | eye buttons | 1 → 2 → 3 → 1 with the host; 1 ↔ 3 in file mode or when the host is down |
| `setOverlay(key, on, then)` | `cycleEye`, `togglePreviewGuides` | `host.toggle(key)` → `window.hostState`; bumps `_hostSeq` |
| `setPreviewGuides(key, on)` / `togglePreviewGuides(key)` | `cycleEye`, Alt+1 / Alt+3 / Alt+2 | Turning the guides off while that overlay is on also turns the overlay off, because an overlay that is on forces its preview guides on |
| `layoutPreviews()` | `updatePaneChrome`, `doRefresh`, `pvResizeObserver`, Manrope load | One scale `z` for all visible previews so the cards fill `#pv`'s width (never above the scale at which the tallest still fits, unless that is under 100%; limits `Z_MIN`..`Z_MAX`). Sets `--z`, the transform and `.shotWrap` size, then `--x0` (text box left edge), `--w`, `--gb` (guide bottom) and the three guide positions, snapped to whole screen pixels |
| `pvResizeObserver` | observes `#pv` (border box) from `bindUi` | `layoutPreviews` |
| `buildRuler(p, w, z)` | `layoutPreviews` | Labels every 100px from the text's left edge, and the width flag (`342 px`) at its right edge. Ticks are a CSS gradient on `.ruler` (10px and 50px) |
| `LEVEL_SHORT`, `SWATCH_LABEL` | `buildToolbar` | Size buttons `XS…XL`; swatch tooltips. Swatch colours are CSS classes `.sw-def/.sw-grey/.sw-blue` |

- **Never use CSS `zoom` on the previews.** It re-lays out the text and changes the wrapping. `--px` (`1px / z`) keeps guides, ticks and hairlines one screen pixel wide at any scale.
- **Font:** `--ui` is Manrope (embedded in `roboto.css`). `--font` must stay exactly `Roboto, sans-serif`.
- **New preview pane:** add a `PANES` entry, the card + strip markup with matching ids, and `--g` / appearance variables for its `.shot`.

## Hook points for add-ons

- **New text format** (e.g. underline): add a key to `plainStyle/pick/same`, a class in `spanFor` + CSS, a toolbar button → `applyFormat`, parsing in `resolveStyle`, output in `exportHTML`.
- **New device**: add to `DEVICES`.
- **New toolbar action** (like Centre): a button in `#tb`, wire it in `buildToolbar()`, optional shortcut in the editor `keydown` handler; snapshot with `pushHistory()` before changing `chars`.
- **New overlay preset**: add a flag to `Overlay`, a branch in `_paint`, a hotkey in `HOTKEYS` + `_proc`, a menu item in `_menu`, a key in `state()`, and a `PANES` entry (card, shot, strip, hotkey) in `renderer.html`; the eye button and `hostState` handling then come from `PANES`.

## Auto-updater

Release builds update themselves from the repo's latest GitHub release. `updater.py` ships in both zips.

| Piece | Called by | Depends on |
|---|---|---|
| `version.json` (`{"version","repo","asset"}`) | `updater.installed()` | Written into each zip by `release.sh` (`git archive --add-virtual-file`); **not committed**, so a git checkout never self-updates |
| `updater.check_and_install()` | `App.check_for_update` (background thread, once per launch, from `main()`) | `latest_release` (GitHub API), `_download` (SHA-256 from the asset's `digest`), `_extract` (one top folder, required files, matching version/asset), `_swap_in` (rename-in with rollback; `version.json` last); stages in `<app>/.update/` |
| `App.update` → `/api/state` `"update"` | `pollHost` → `hostState` → `showUpdate()` | `#updBtn` in `#top` ("Updated to vX — Restart"); toggle/nudge replies omit `update`, so the page only reacts when the key is present |
| `POST /api/restart` → `App.restart()` | `#updBtn` click (after `await saveSettings()`) | Spawns `updater.relaunch_args()` (`--restarted`), then `App.quit()`; the new copy retries `acquire_single_instance` for up to 15 s |
| `update.log` in the data folder | `log_update()` | Every failed check and every install; failures never interrupt the app |

Files removed from a release are left behind (harmless). Settings live in the data folder, so updates never touch them.
