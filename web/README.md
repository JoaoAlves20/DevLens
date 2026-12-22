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
```

To see a change, build it and run `uv run devlens serve`: the server only answers its own pages
(D-112), so `next dev` on another port cannot reach the API.

- `app/`: the pages: `page.tsx` (analyses) and `analysis/page.tsx` (dashboard).
- `components/ui.tsx`: the HUD components ([visual direction](../docs/design/visual-direction.md)).
- `lib/`: the API, the words in English and Portuguese, and what the dashboard computes from the
  report.
- `app/fonts/`: JetBrains Mono and Inter (Latin characters only), under the SIL Open Font License.
