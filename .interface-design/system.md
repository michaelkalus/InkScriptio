# Inkscriptio Design System

Django templates + Tailwind CSS (CDN) + HTMX + Alpine.js.

## Direction

**"The Scribe's Desk"** — A warm, refined interface drawn from the ink-and-manuscript world of the product name. Professional like a document management system, warm like a writing environment. The interface should feel like quality stationery, not a template.

**Typography:** Lora (serif) for headings — because this product is about *text*, the typography should care about text. DM Sans for body/UI — clean, modern, readable at all sizes.

**Color temperature:** Warm neutrals (Tailwind `stone-*`) replace cold grays. Deep ink navy (`ink-*` custom palette) replaces generic bright blue. Semantic colors (green/red/yellow) remain standard for universal recognition.

**Depth:** Shadows for elevation. Border-based separation where cards meet backgrounds.

**Navbar:** Dark ink (`bg-ink-900`) with pill-style active indicators — the strongest visual identity element.

## Fonts

Loaded via Google Fonts in `base.html`.

| Token | Font | Weights | Usage |
|-------|------|---------|-------|
| `font-display` | Lora | 500, 600, 700 | Page headings, section headings, stat values, brand name |
| `font-body` | DM Sans | 400, 500, 600, 700 | Body text, labels, buttons, inputs — set on `<body>` |

## Colors

### Neutrals — `stone-*` (warm grays)

All neutral UI uses Tailwind's built-in `stone` palette. Never use `gray-*`.

| Role | Token |
|------|-------|
| Page background | `bg-stone-50` |
| Card background | `bg-white` |
| Text primary | `text-stone-900` |
| Text secondary | `text-stone-500` |
| Text tertiary | `text-stone-400` |
| Borders | `border-stone-200` |
| Input borders | `ring-stone-300` |
| Dividers | `divide-stone-200` |

### Primary — `ink-*` (custom deep navy)

Defined in `tailwind.config` in `base.html`. A warm, desaturated navy that reads as "ink."

```
ink-50:  #f0f3f7    ink-500: #4a6e91
ink-100: #d9e2ec    ink-600: #385573  ← primary actions
ink-200: #b3c5d7    ink-700: #2b4059  ← login button, emphasis
ink-300: #8da8c2    ink-800: #1e2d40  ← active nav pill
ink-400: #678bac    ink-900: #141d2b  ← navbar background
                    ink-950: #0b1018
```

| Role | Token |
|------|-------|
| Primary button bg | `bg-ink-600` |
| Primary button hover | `hover:bg-ink-500` |
| Primary text/links | `text-ink-600` |
| Focus rings | `focus:ring-ink-600` |
| Info toast | `bg-ink-50 text-ink-800 border-ink-200` |

### Semantic

Standard Tailwind colors — do not override.

| Role | Tokens |
|------|--------|
| Success | `green-*` (400 icon, 100/800 badge, 50/700 alert) |
| Danger | `red-*` (400 icon, 100/800 badge, 50/700 alert, 600 text) |
| Warning | `yellow-*` only. Never `amber-*`. |
| Media/video | `purple-500` (icon accent) |

**Banned:** `gray-*` (use `stone-*`), `blue-*` (use `ink-*`), `amber-*` (use `yellow-*`), `indigo-*`.

## Spacing

Base: 4px (Tailwind default)

| Token | Value | Usage |
|-------|-------|-------|
| `mt-1` | 4px | Label-to-helper |
| `mt-2` | 8px | Label-to-input |
| `gap-2` | 8px | Inline button groups |
| `mb-4` | 16px | Subsection spacing |
| `gap-4` | 16px | Grid gaps |
| `mb-6` | 24px | Section spacing |
| `space-y-6` | 24px | Form field vertical rhythm |
| `mb-8` | 32px | Page header bottom margin |

## Depth

| Level | Class | Usage |
|-------|-------|-------|
| Flat | (none) | Inline elements |
| Resting | `shadow-sm` | Buttons, inputs |
| Elevated | `shadow` | Cards, panels |
| Floating | `shadow-lg` | Dropdowns, toasts |
| Modal | `shadow-xl` | Modal panels |

## Radius

| Token | Usage |
|-------|-------|
| `rounded-md` | Buttons, inputs, dropdowns, alerts, nav pills |
| `rounded-lg` | Cards, modals, toasts, video players |
| `rounded-full` | Badges, status dots |

## Layout

| Token | Value |
|-------|-------|
| Container | `max-w-7xl mx-auto px-4 sm:px-6 lg:px-8` |
| Main padding | `py-10` |
| Navbar height | `h-16` |
| Navbar bg | `bg-ink-900 border-b border-ink-800` |
| Active nav | `rounded-md bg-ink-800 text-white` |
| Inactive nav | `text-ink-200 hover:bg-ink-800/50 hover:text-white` |

## Components

### Navbar

Dark ink background. Pill-style active indicators. Brand in `font-display`.

```
nav: bg-ink-900 border-b border-ink-800
active link: rounded-md bg-ink-800 px-3 py-2 text-sm font-medium text-white
inactive link: rounded-md px-3 py-2 text-sm font-medium text-ink-200 hover:bg-ink-800/50 hover:text-white transition-colors
username: text-sm text-ink-400
actions: text-sm text-ink-300 hover:text-white transition-colors
```

### Page Header

```html
<div class="md:flex md:items-center md:justify-between mb-8">
    <div class="min-w-0 flex-1">
        <h2 class="text-2xl font-display font-bold leading-7 text-stone-900 sm:truncate sm:text-3xl sm:tracking-tight">
            {Title}
        </h2>
    </div>
    <div class="mt-4 flex md:ml-4 md:mt-0">{Actions}</div>
</div>
```

### Button — Primary

```
rounded-md bg-ink-600 px-3 py-2 text-sm font-semibold text-white shadow-sm hover:bg-ink-500 transition-colors
```

### Button — Secondary

```
rounded-md bg-white px-3 py-2 text-sm font-semibold text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 hover:bg-stone-50 transition-colors
```

### Button — Soft (colored)

```
rounded-md bg-{color}-50 px-3 py-2 text-sm font-semibold text-{color}-700 hover:bg-{color}-100
```

Colors: `ink` (edit), `green` (export), `red` (delete), `yellow` (cancel).

### Button — Small

```
rounded-md bg-ink-600 px-2 py-1 text-xs font-semibold text-white shadow-sm hover:bg-ink-500
```

### Input — Text/Select

```
block w-full h-9 rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 placeholder:text-stone-400 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:text-sm sm:leading-6
```

Explicit `h-9` (36px) on all single-line inputs and selects — browsers render these element types at slightly different heights even with identical padding. Textareas use `py-1.5` without `h-9` (height comes from `rows` attribute).

### Input — Checkbox

```
h-4 w-4 rounded border-stone-300 text-ink-600 focus:ring-ink-600
```

### Card

```
bg-white shadow sm:rounded-lg
```

Inner padding: `px-4 py-5 sm:p-6`

### Card — Stat (compact)

```
bg-white rounded-lg shadow px-4 py-3
```

Stat values use `font-display`: `text-2xl font-display font-semibold text-stone-900`

### Badge — Status

```
inline-flex items-center rounded-full bg-{color}-100 px-2.5 py-0.5 text-xs font-medium text-{color}-800
```

Colors: `yellow` (pending), `ink` (processing), `green` (completed), `red` (failed), `stone` (cancelled).

### Status Dot

```
inline-flex h-2 w-2 rounded-full bg-{color}-400
```

### Alert

```
rounded-md bg-{color}-50 p-4
```

Inner: icon `h-5 w-5 text-{color}-400` + `ml-3` text div.

### Alert — Left Border

```
bg-{color}-50 border-l-4 border-{color}-400 shadow sm:rounded-lg
```

### Dropdown Menu

```
absolute right-0 mt-2 w-{size} rounded-md bg-white shadow-lg ring-1 ring-black ring-opacity-5 z-10
```

Items: `block px-4 py-2 text-sm text-stone-700 hover:bg-stone-100`

### Modal

Backdrop: `fixed inset-0 bg-stone-500 bg-opacity-75`
Panel: `relative bg-white rounded-lg shadow-xl max-w-sm w-full p-6`

### Toast

```
rounded-lg px-4 py-3 shadow-lg text-sm font-medium max-w-sm border
```

Position: `fixed bottom-4 right-4 z-50`

### Empty State

Icon: `mx-auto h-12 w-12 text-stone-400`
Title: `mt-2 text-sm font-semibold text-stone-900`
Description: `mt-1 text-sm text-stone-500`

### Tab Bar

Active: `border-b-2 border-ink-500 text-ink-600`
Inactive: `border-b-2 border-transparent text-stone-500 hover:border-stone-300 hover:text-stone-700`

## Rules

1. **No `gray-*`** — use `stone-*` for all neutrals
2. **No `blue-*`** — use `ink-*` for primary accent
3. **No `amber-*`** — use `yellow-*` for warnings
4. **No arbitrary height values** — use `py-1.5` for inputs
5. **No inline event handlers** — use `addEventListener` or Alpine directives
6. **z-index scale** — `z-10` (dropdowns), `z-20` (nested), `z-50` (modals/toasts)
7. **All headings** must use `font-display`
8. **All `<script>` tags** must include `nonce="{{ request.csp_nonce }}"`
9. **Button padding** — `px-3 py-2` standard, `px-2 py-1` small
10. **Card inner padding** — `px-4 py-5 sm:p-6` standard, `px-4 py-3` compact
