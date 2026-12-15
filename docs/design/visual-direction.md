# Visual direction: the DevLens HUD

- **Decision:** [D-028](../../DECISIONS.md)
- **Applies to:** the local web UI (`devlens serve`, Days 15 – 17) and the static demo

DevLens should feel like a heads-up display for a codebase: a dark control room
where the architecture is the centre of the screen and every number is one glance
away. The reference is a sci-fi HUD (dense, luminous, precise), not a generic
admin template.

This document sets the direction. Exact values are refined when the design system is
built on Day 15, and any significant change is a new decision.

## Principles

1. **The graph is the hero.** The dependency graph (or treemap / matrix) fills the
   centre; everything else is a panel around it.
2. **Dense but calm.** A lot of information on screen, organized in small labelled
   panels with a clear hierarchy. No decoration that carries no data.
3. **Light means signal.** Glow and saturated colour are reserved for what matters:
   the selected node, critical findings, the health score. Everything else is muted.
4. **Every number leads somewhere.** Clicking a metric, a finding or a node opens its
   evidence (file and line) in the inspector.
5. **Motion explains.** Animations show cause and effect (a selection propagating
   through the blast radius, panels sliding in) and respect `prefers-reduced-motion`.

## Layout

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ logo · repository input · Analyze · Reset                     export · links │
├───────────────┬───────────────────────────────────────────────┬───────────────┤
│ HEALTH SCORE  │  [Graph] [Treemap] [Matrix] [Tree]   zoom/fit │ FILE          │
│ ring  40/100  │                                               │ name · path   │
│               │                                               │               │
│ COLOUR BY     │            dependency graph                   │ BLAST RADIUS  │
│ folder/layer/ │     clustered by folder, labelled hulls       │ impact bar    │
│ churn         │                                               │ affected list │
│               │                                               │               │
│ files · funcs │                                               │ CONNECTIONS   │
│ links · LOC   │                                               │ OWNERSHIP     │
│ language bar  │                                               │ FUNCTIONS     │
│               │                                               │               │
│ EXPLORER      │                                               │ tabs: File ·  │
│ folder tree   │  status chips: files · links · affected       │ Patterns ·    │
│               │                                               │ Security      │
└───────────────┴───────────────────────────────────────────────┴───────────────┘
```

- **Left sidebar:** health score ring, "colour by" switch (folder / layer / churn),
  key numbers (files, functions, dependencies, lines of code), language bar and the
  file explorer tree, which filters the canvas.
- **Centre canvas:** view switcher (Graph, Treemap, Matrix, Tree), zoom controls,
  folder clusters drawn as translucent hulls with labels, and status chips at the
  bottom.
- **Right inspector:** details of the selection: path and size, blast radius with
  severity badge and affected files, connections, ownership (from git history) and
  functions with lines and complexity.

On narrow screens the side panels become drawers over the canvas.

## Colour

Dark, near-black blue background with one neon primary and a few semantic accents.

| Token | Value | Use |
|---|---|---|
| `--bg` | `#06080c` | Page background |
| `--panel` | `#0b1017` | Panels and sidebars |
| `--panel-2` | `#111823` | Raised elements, inputs |
| `--line` | `#1b2533` | Borders, grid, idle edges |
| `--text` | `#d8e1ec` | Main text |
| `--muted` | `#6b7a8f` | Labels, secondary text |
| `--primary` | `#2ef2a0` | Neon green: primary actions, selection, healthy |
| `--edge` | `#34d5c8` | Cyan: highlighted dependency edges |
| `--node` | `#ff9f43` | Orange: default file nodes |
| `--warn` | `#f5c542` | Warnings |
| `--critical` | `#ff4d61` | Critical findings, the score when low |
| `--cluster` | `#a78bfa` | Purple: folder hull labels |

Glow is a soft `box-shadow` / SVG blur in the token colour, used only on selected or
critical elements. Contrast for text stays at WCAG AA (4.5:1) or above.

## Type

- **JetBrains Mono** for labels, numbers, paths and panel titles (uppercase, letter
  spacing). This carries most of the HUD feel.
- **Inter** for longer text (finding descriptions, help).
- Numbers use tabular figures so counters do not jump.

## Components to build on Day 15

Health score ring · stat tile · language bar · panel with uppercase title and
collapse · tabs · chip / badge (severity) · tree view · impact bar · list with
metric pills · tooltip · empty and loading states (scanning animation).

## Not in scope

- A light theme (may come later; tokens make it possible).
- Copying the look of any existing product: DevLens keeps its own name, logo and
  details. The direction is a style, not a clone.
