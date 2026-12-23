# web/

The interface of `devlens serve`: Next.js + TypeScript, exported to static files
([ADR 0002](../docs/adr/0002-technology-stack.md)). The build is committed in
`src/devlens/server/static/`, so installing DevLens never needs Node (D-115), and CI checks that it
matches this source.

```bash
cd web
npm ci
npm run types    # TypeScript types of the report, from schema/report.schema.json
npm run check    # type check
npm test         # unit tests (Vitest)
npm run build    # build and copy to src/devlens/server/static: commit the result
npm run build:demo   # the static demo in out/, which reads files instead of the API (docs/demo.md)
```

To see a change, build it and run `uv run devlens serve`: the server only answers its own pages
(D-112), so `next dev` on another port cannot reach the API.

- `app/`: the pages: `page.tsx` (analyses) and `analysis/page.tsx` (dashboard).
- `components/ui.tsx`: the HUD components ([visual direction](../docs/design/visual-direction.md)).
- `components/Graph.tsx`, `GraphView.tsx` and `FileDetails.tsx`: the dependency graph on a canvas
  (d3-force) and the details of a file.
- `lib/`: the API, the words in English and Portuguese, and what the dashboard computes from the
  report; `lib/graph.ts` repeats in TypeScript the folder groups of the diagram and the blast
  radius of the architecture, and its tests check them.
- `app/fonts/`: JetBrains Mono and Inter (Latin characters only), under the SIL Open Font License.
