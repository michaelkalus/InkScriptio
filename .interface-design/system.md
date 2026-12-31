# InkScriptio Design System

One look for the InkScriptio product family:

| Surface | Stack | Source of truth for its tokens |
|---------|-------|--------------------------------|
| Web app (this repo) | Django templates + Tailwind CSS (CDN) + HTMX + Alpine.js | `tailwind.config` in `templates/base.html` |
| Product website (`InkScriptio-website`) | Next.js, plain CSS variables | `app/globals.css` |
| InkScriptio Go (ESP32-S3 device, `ai-noter-device`) | LVGL 8.4 on a 240x240 ST7789 + an on-device HTML portal | this file, section "InkScriptio Go" |

This file describes what the code does, not what it once aimed for. Audited against `dev` on 2026-12-20, after the "one look on every page" redesign of 2026-12-08/09. When the code and this file disagree, fix one of them in the same change.

## Direction

**Ink on paper, set in a technical face.** The product turns speech into text people read, search and correct, so the text itself is the interface: white paper, warm grey structure, one deep ink colour taken from the logo. No decoration, no gradients, no second accent. The redesign dropped the earlier serif "scribe's desk" look (Lora + DM Sans, dark navbar) for a calmer, document-like tool that matches the website.

- **Who:** someone who just came out of a meeting, or is about to send minutes. They want the transcript, fast, and they want to trust it.
- **Focal point per page:** the one thing to do next. On the dashboard that is "New transcription", on the detail page the transcript itself, on InkScriptio Go the recording state.
- **Feel:** quiet, precise, readable for a long time. Density is medium: tables and lists are compact (`py-3.5` rows, `text-sm`), reading areas get air.

## Type

Loaded from Google Fonts in `base.html`; the website loads the same family.

| Token | Font | Usage |
|-------|------|-------|
| `font-body` | IBM Plex Sans 400/500/600/700 | everything, set on `<body>` |
| `font-display` | IBM Plex Sans (same family) + `letter-spacing: -0.015em` | page and section headings, stat values. Same face as body: hierarchy comes from size, weight and tracking, not from a second typeface |
| `font-mono` | IBM Plex Mono 400/500 + `tabular-nums` | timestamps, durations, file sizes, counters, keys and secrets |

Scale in use (Tailwind steps): `text-xs` 12 (meta, table header, chips) · `text-sm` 14 (default UI text, ~470 uses) · `text-base` 16 (section heading) · `text-lg` 18 (card heading) · `text-xl` 20 (hero heading) · `text-2xl` -> `sm:text-[1.75rem]` 24/28 (page title).

Weights: `font-medium` for labels and links, `font-semibold` for headings and buttons, `font-bold` only on error pages. Three levels at one size come from weight + colour: value `stone-900` 600, label `stone-600` 500, meta `stone-500` 400.

Section label: `text-xs font-semibold uppercase tracking-wide text-stone-500`.

## Colour

### Neutrals: `stone-*` (warm grey)

| Role | Token |
|------|-------|
| Page background | `bg-stone-50` |
| Card / table / nav background | `bg-white` |
| Text primary | `text-stone-900` |
| Text secondary | `text-stone-600` (copy under headings, nav links) |
| Text meta | `text-stone-500` |
| Placeholder / disabled / icons | `text-stone-400` |
| Borders and dividers | `border-stone-200`, `divide-stone-200` |
| Control outline | `ring-1 ring-inset ring-stone-300` |
| Row hover, table header band | `bg-stone-50` |

### Brand: `ink-*` (built around the logo ink `#093c5b` = 600)

```
ink-50  #f0f5f9   ink-500 #2a6489   <- primary hover
ink-100 #dce7ef   ink-600 #093c5b   <- primary action, links, active nav, focus ring, progress fill
ink-200 #b7cddd   ink-700 #08324c   <- text on ink-50 (active menu item, tag chip)
ink-300 #88abc4   ink-800 #0a2a3e   <- link hover, info toast text
ink-400 #5585a7   ink-900 #071f2f
                  ink-950 #04131d
```

Website names for the same world: `--brand #093c5b`, `--brand-hover #0d5480`, `--brand-deep #062c43` (dark band, footer), `--on-dark #e3ebf0`, `--on-dark-muted #c4d2dc`, `--dark-line #21455d`.

Ink is the only accent. It marks *action* and *where you are*; it never decorates.

### Semantic

| Meaning | Family | Typical use |
|---------|--------|-------------|
| Success / done | `green-*` | toast, completed badge |
| Error / destructive | `red-*` | failed state (`text-red-700`), delete button, error alerts |
| Attention / expiring / shared / flagged | `amber-*` | retention "will be deleted on", "shared" chip, flagged segment (`bg-amber-50 border-l-2 border-amber-400`), rate-limit and secret-once notices |
| Pending (legacy) | `yellow-*` | still in toasts (warning) and `status_badge.html` (pending/downloading). Migrate to `amber-*`; add no new `yellow-*` |
| Processing | `ink-*` | processing badge, progress bars |

**Do not use:** `gray-*`, `slate-*`, `zinc-*` (use `stone-*`); `blue-*`, `indigo-*`, `sky-*` (use `ink-*`). Known drift to fix: `blue-*` in `accounts/login.html` (info box) and `core/partials/file_row.html` (one badge).

## Depth

Hairlines, not floating cards. `shadow` and `shadow-sm` are redefined in `tailwind.config` to a 1px ink-tinted ring plus a soft 1-2px edge:

```
0 0 0 1px rgb(9 60 91 / 0.07), 0 1px 2px rgb(9 60 91 / 0.04)
```

| Level | How |
|-------|-----|
| Flat surface (table, list, panel) | `border border-stone-200` on `bg-white` |
| Control (button, input) | `shadow-sm` (= hairline) or `ring-1 ring-inset ring-stone-300` |
| Floating (account menu, dropdown, toast) | `shadow-lg ring-1 ring-stone-200` |
| Modal | `shadow-xl` over a `bg-stone-500/75` backdrop |

## Radius

Overridden in `tailwind.config`: `rounded-md` = **4px** (controls, alerts, nav items, ~220 uses), `rounded-lg` = **6px** (cards, tables, menus, modals, toasts). `rounded` (4px) for chips, `rounded-full` for avatars, status dots, progress bars, pill badges.

## Spacing and layout

Base unit 4px (Tailwind default).

| Token | Value |
|-------|-------|
| Container | `mx-auto max-w-7xl px-4 sm:px-6 lg:px-8` |
| Main padding | `py-10` |
| Navbar | `h-14`, white, `border-b border-stone-200`, `z-30` |
| Page header to content | `mb-8` |
| Between sections | `mt-8` / `mt-10` |
| Card inner padding | `px-4 py-5 sm:p-6` standard, `px-4 py-3` compact |
| Table row | `px-4 py-3.5` |
| Form field rhythm | `space-y-6`, label to input `mt-2`, helper `mt-1` |

## Components

### Navbar

White bar, logo left, primary sections with an **underline** indicator, actions right.

```
section link (active):   inline-flex items-center border-b-2 border-ink-600 text-ink-600 font-medium
section link (inactive): border-b-2 border-transparent text-stone-600 hover:text-ink-600 hover:border-stone-300
secondary action:        rounded-md px-3 py-2 text-sm font-medium text-stone-700 ring-1 ring-inset ring-stone-300 hover:bg-stone-50
                         (Record, "beta" in text-[11px] text-stone-500)
primary action:          rounded-md bg-ink-600 px-3 py-2 text-sm font-semibold text-white hover:bg-ink-500
                         (New Transcription; hidden on the dashboard, where the hero owns it)
account:                 h-9 w-9 rounded-full bg-ink-50 text-xs font-semibold text-ink-600 ring-1 ring-inset ring-ink-100 (initials)
menu item active:        bg-ink-50 text-ink-700
```

Mobile: icon-only primary action + menu button (`h-10 w-10`); the menu repeats every desktop item.

### Page header

```html
<h1 class="text-2xl font-display font-semibold text-stone-900 sm:text-[1.75rem] sm:leading-9">{Title}</h1>
```

Actions sit to the right (`md:flex md:items-center md:justify-between mb-8`).

### Hero / "next step" panel (signature)

The one call to action of a page, tinted with ink instead of lifted with a shadow. Used for the dashboard "New transcription" drop zone and for the running-transcription status.

```
rounded-lg border border-ink-200 bg-ink-50/60 px-5 py-6 sm:px-8 sm:py-8
dragging: border-ink-500 bg-ink-100/70
heading:  text-xl font-display font-semibold text-stone-900
```

### Buttons

```
primary:    rounded-md bg-ink-600 px-3 py-2 text-sm font-semibold text-white shadow-sm hover:bg-ink-500
            (px-4 py-2.5 inside a hero panel; disabled:opacity-50)
secondary:  rounded-md bg-white px-3 py-2 text-sm font-semibold text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 hover:bg-stone-50
quiet:      like secondary with font-medium text-stone-700/800 and no shadow (toolbars, "Paste a link")
soft:       rounded-md bg-{ink|green|red}-50 px-3 py-2 text-sm font-semibold text-{c}-700 hover:bg-{c}-100
danger:     rounded-md bg-red-600 ... hover:bg-red-500 (confirm dialogs only)
small:      px-2 py-1 text-xs (px-3 py-1.5 text-sm in toolbars)
focus:      focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink-600
text link:  font-medium text-ink-600 hover:text-ink-800 (underline underline-offset-2 inside prose)
```

### Inputs

```
text/select:    block w-full h-9 rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 placeholder:text-stone-400 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:text-sm sm:leading-6
select:         + pl-3 pr-8 (chevron comes from the global select rule in base.html)
checkbox/radio: accent-color #093c5b (global rule); h-4 w-4 rounded border-stone-300 text-ink-600
```

`h-9` on every single-line input and select; textareas take their height from `rows`.

### Transcription table (`core/partials/transcription_table.html`, shared by dashboard and list)

```
frame:   overflow-hidden rounded-lg border border-stone-200 bg-white
header:  border-b border-stone-200 bg-stone-50 px-4 py-2 text-xs font-medium text-stone-600
rows:    divide-y divide-stone-200; row px-4 py-3.5 hover:bg-stone-50
title:   font-medium text-stone-900 truncate group-hover:underline
meta:    mt-0.5 text-xs text-stone-500; durations and dates in font-mono
```

Only unfinished rows show a status; completed is the silent default. Failed = `font-medium text-red-700`, cancelled = `text-stone-600`, otherwise `status_badge.html`.

### Chips and badges

```
tag:          rounded bg-ink-50 px-1.5 py-0.5 text-ink-700
summary flag: rounded px-1.5 py-0.5 ring-1 ring-inset ring-stone-300 text-stone-600
shared:       rounded bg-amber-50 px-1.5 py-0.5 text-amber-800 ring-1 ring-inset ring-amber-200
status pill:  inline-flex items-center rounded-full bg-{c}-100 px-2.5 py-0.5 text-xs font-medium text-{c}-800
              pending/downloading yellow (-> amber), processing ink (+ spinner), completed green, failed red, cancelled stone
```

### Progress

```
track:         h-1.5 overflow-hidden rounded-full bg-ink-100
fill:          h-full rounded-full bg-ink-600 transition-all duration-300
indeterminate: .progress-indeterminate (ink-600 / ink-200 sliding gradient, 1.5s linear)
```

### Alerts and notices

```
alert:          rounded-md bg-{c}-50 p-4; icon h-5 w-5 text-{c}-400; text ml-3
notice (amber): rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900
```

### Toast

`fixed bottom-4 right-4 z-50`; `rounded-lg px-4 py-3 shadow-lg text-sm font-medium max-w-sm border`, colour per type (`green`, `red`, `yellow` -> amber, `ink` for info). Errors stay 6s, others 4s.

### Menus and modals

Dropdown: `absolute right-0 z-20 mt-2 rounded-lg bg-white py-1 shadow-lg ring-1 ring-stone-200`; items `px-4 py-2 text-sm text-stone-700 hover:bg-stone-50`; groups split by `border-t border-stone-100`; enter `ease-out duration-100` opacity only.
Modal: panel `rounded-lg bg-white shadow-xl sm:max-w-md|lg`, backdrop `bg-stone-500/75`.

### Empty state

A plain sentence in the frame the content would use: `rounded-lg border border-stone-200 bg-white px-4 py-4 text-sm text-stone-600`. Icon variant: `h-12 w-12 text-stone-400`, title `text-sm font-semibold text-stone-900`.

### Tabs

Active `border-b-2 border-ink-600 text-ink-600`, inactive `border-transparent text-stone-500 hover:border-stone-300 hover:text-stone-700`. Same underline language as the navbar.

## Rules

1. Neutrals are `stone-*`, the accent is `ink-*`, attention is `amber-*`. Nothing else for those roles.
2. One primary (`bg-ink-600`) button per view; the rest are secondary or quiet.
3. Every number that changes or lines up (time, duration, size, count) is `font-mono` (tabular).
4. Headings use `font-display`; error pages (`404`/`500`) are a known exception to fix.
5. Radius only `md` (4px), `lg` (6px) or `full`.
6. Depth is hairline; `shadow-lg`/`shadow-xl` only for things that float above the page.
7. z-index: `z-10` local, `z-20` menus, `z-30` navbar, `z-50` toasts and modals.
8. No inline event handlers; every `<script>` carries `nonce="{{ request.csp_nonce }}"`.
9. Every interactive element has hover and `focus-visible` (ink-600 outline) states.
10. UI text is translated (`{% trans %}`); Czech and English must both fit the layout.

---

# InkScriptio Go

The pocket recorder (Waveshare ESP32-S3-LCD-1.54: 240x240 IPS, three side buttons: **PWR** in the middle, **+/KEY** and **BOOT** at the ends, up/down by position; no touch). Same product, same ink, different medium: a small, always-dark screen read at a glance, and a phone-sized web portal served by the device itself, often with no internet.

Device code rules still apply: no diacritics in C source (UI strings are ASCII). Content shown on screen (titles, transcripts, SSIDs) may contain Czech letters, so fonts cover Latin-1 + Latin Extended-A.

## Device screen (LVGL)

### Direction

The website's **dark ink band** (`--brand-deep`, `--on-dark`) is the device's whole world: an ink-dark screen, pale text, one bright state colour at a time. Dark because the device lies on a meeting table and must not glow; ink because it is the same brand, not a generic black UI.

- **Focal point:** whether it is recording, and for how long. While recording, the REC timer is the largest element on screen.
- **Glance order:** state (REC / idle) > timer > queue and network > battery.

### Palette (`lv_color_hex`; panel is RGB565 with `CONFIG_LV_COLOR_16_SWAP`)

| Token (C name) | Hex | From | Use |
|---|---|---|---|
| `GO_BG` | `0x071F2F` | ink-900 | screen background |
| `GO_RAISED` | `0x0A2A3E` | ink-800 | title bar, detail panel |
| `GO_SELECT` | `0x093C5B` | ink-600 | selected list row (fill) |
| `GO_SELECT_EDGE` | `0x5585A7` | ink-400 | 3px left bar on the selected row |
| `GO_LINE` | `0x21455D` | website `--dark-line` | dividers |
| `GO_TEXT` | `0xE3EBF0` | website `--on-dark` | primary text |
| `GO_TEXT_2` | `0xB7CDDD` | ink-200 | secondary text |
| `GO_MUTED` | `0x88ABC4` | ink-300 | meta: dates, sizes, battery, hints |
| `GO_REC` | `0xF87171` | red-400 | recording dot and timer, errors |
| `GO_OK` | `0x4ADE80` | green-400 | done / uploaded |
| `GO_WAIT` | `0xFBBF24` | amber-400 | pending, queue, low battery |
| `GO_SPLASH_BG` | `0xFFFFFF` | paper | boot splash only (logo on white, as on the web) |

Contrast on `GO_BG` (WCAG): TEXT 14.0, TEXT_2 10.3, MUTED 7.0, REC 6.1, OK 9.7, WAIT 10.1. On `GO_SELECT` MUTED drops to 4.8 and REC to 4.2, so a selected row shows its meta in `GO_TEXT_2` and state only as an icon. The BG -> RAISED -> SELECT ladder is steeper than on the web on purpose: a small IPS panel seen at an angle washes out 2-3% steps.

All colours live in one header, `components/ui/include/ui_theme.h`; no hex literals elsewhere in `ui*.c`.

### Type

Generated by `components/ui/fonts/gen_fonts.sh` (pinned `@ibm/plex-sans`, `@ibm/plex-mono` and `lv_font_conv` from npm; 4 bpp; text ranges `0x20-0x7F,0xA0-0x17F,0x2013,0x2014,0x2018-0x201A,0x201C-0x201E,0x2026`). IBM Plex is SIL OFL 1.1; the licence ships next to the fonts. Fallbacks (`ui_theme.c`): mono -> text (Czech letters in SSIDs) -> `lv_font_montserrat_14` (`LV_SYMBOL_*` glyphs).

| Font | Source | Use |
|---|---|---|
| `go_font_text_14` | IBM Plex Sans Medium 14 | lists, labels, transcript preview |
| `go_font_title_18` | IBM Plex Sans SemiBold 18 | screen titles, file name in detail |
| `go_font_mono_14` | IBM Plex Mono Medium 14, printable ASCII | IP address, battery, dates, queue count |
| `go_font_timer_40` | IBM Plex Mono SemiBold 40, digits + `:` only | REC timer |

### Layout

| Token | Value |
|---|---|
| Screen | 240 x 240, safe inset 8px (the bezel rounds the corners) |
| Base unit | 4px |
| Title bar | 28px, `GO_RAISED`, title left in `go_font_title_18` |
| List row | 32px, 8px horizontal padding, 16px icon + 6px gap |
| Main screen | top row (inset 8): mode left `GO_TEXT_2`, battery right mono; product name y 84 (title font); REC y 64 + timer y 96 while recording; activity y 144; bottom row: network left mono, queue right mono `GO_WAIT` |
| Radius | 0 on full-width rows and bars; 4px on chips and pills (web `rounded-md`) |

### States

| State | Look |
|---|---|
| Idle | product name in `GO_TEXT_2` (title font), centred |
| Recording | red dot + `REC` in `GO_REC`, timer in `go_font_timer_40` `GO_TEXT`; nothing else competes |
| Activity text | colour by meaning: `HOTOVO` `GO_OK`; `CHYBA`, `PLNO`, `NET?`, `MODE ERR` `GO_REC`; `UPLOAD`, `PREPIS`, `BUSY` `GO_WAIT` |
| Queue | upload symbol + count in `GO_WAIT`, bottom right |
| Battery | `87% ` + battery symbol in `GO_MUTED`; below 15% and not charging `GO_WAIT`; charge symbol first while charging |
| Setup (portal) mode | network label grows upward: AP name, password, IP in `GO_TEXT_2` |
| Done | check in `GO_OK`, in lists and for ~2s after an upload |
| Error | one short line in `GO_REC`; details live on the web portal |
| Selected row | `GO_SELECT` fill + 3px `GO_SELECT_EDGE` left bar (the web's "where you are" underline, turned sideways) |

No animation except the recording dot (1 Hz blink) and list scrolling: every redraw costs SPI bandwidth and battery.

## Device web portal (`svc_wifi`, `portal_html.c`)

Served by the device on the home network or on its own access point, usually with **no internet**: no web fonts, no CDN, inline CSS only, sent with every page, so it stays under 2.5 KB (host test `test_portal_html` enforces < 2560 B). Light mode follows the web app; dark mode follows the website's dark band (the app itself has no dark mode). The implementation is `portal_html_css` in `components/svc_wifi/portal_html.c`; the tokens below are its contract.

```css
:root{color-scheme:light dark;
  --bg:#fafaf9;      /* stone-50 */
  --card:#fff;
  --fg:#1c1917;      /* stone-900 */
  --mut:#78716c;     /* stone-500 */
  --line:#e7e5e4;    /* stone-200 */
  --ctl:#d6d3d1;     /* stone-300, control outline */
  --acc:#093c5b;     /* ink-600 */
  --acch:#2a6489;    /* ink-500, hover */
  --on:#fff;         /* text on --acc */
  --ok:#15803d;  --okb:#f0fdf4;   /* green-700 / green-50 */
  --bad:#b91c1c; --badb:#fef2f2;  /* red-700 / red-50 */
  --wait:#92400e;--waitb:#fffbeb; /* amber-800 / amber-50 */
}
@media(prefers-color-scheme:dark){:root{
  --bg:#04131d;      /* ink-950 */
  --card:#071f2f;    /* ink-900 */
  --fg:#e3ebf0;      /* website --on-dark */
  --mut:#88abc4;     /* ink-300 */
  --line:#21455d;    /* website --dark-line */
  --ctl:#2a6489;     /* ink-500 */
  --acc:#b7cddd;     /* ink-200 */
  --acch:#dce7ef;    /* ink-100 */
  --on:#04131d;
  --ok:#4ade80;  --okb:#052e16;
  --bad:#f87171; --badb:#450a0a;
  --wait:#fbbf24;--waitb:#451a03;
}}
body{font:15px/1.5 'IBM Plex Sans',system-ui,sans-serif}   /* 15px: read on a phone */
```

| Portal | Web app equivalent |
|---|---|
| `.card`, list item | flat surface: `1px var(--line)` border, radius **6px**, padding 16px, no shadow |
| `button`, `.btn` | primary: `var(--acc)` with `var(--on)` text, radius **4px**, padding 8px 12px, weight 600, hover `var(--acch)` |
| `.btn.q` | secondary: transparent, `1px var(--ctl)`, `var(--fg)`; every link-button after the first one on a card |
| `button.sec` | destructive secondary: like `.q` with `var(--bad)` text |
| inputs | 36px high, radius 4px, `1px var(--ctl)`, browser focus ring, checkboxes `accent-color: var(--acc)` |
| WiFi picker, selected network | `box-shadow: inset 3px 0 0 var(--acc)` (the left-bar marker shared with the device screen) |
| `.b.ok / .b.bad / .b.wait` | status pills, radius full, 12px/500. Only unfinished or failed recordings get one |
| `h1` | 20px/600 |
| recording name | `.n a`: 600, `var(--fg)` (like the web table title), meta line `.mut` |

Mobile-first (max-width 40rem), one primary button per page.

## Keeping the repos in step

- This file is tracked in git in the InkScriptio repo (`.interface-design/system.md`). The device repo has a gitignored symlink at the same path, so both projects read one file.
- A change to the brand ramp, fonts or radius in `templates/base.html` or the website's `globals.css` updates this file in the same PR, including the InkScriptio Go tables.
- Device colours live only in `ui_theme.h` and in the portal CSS block; both use the token names above.
