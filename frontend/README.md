# Frontend

React and TypeScript, built with Vite. The [main README](../README.md) explains how to
run it together with the backend.

```sh
npm run dev         # with hot reloading, on http://localhost:5173
npm run build       # type-check, then build into dist/, which the backend serves
npm run lint        # oxlint
npm run typecheck
npm test            # Vitest, on the files named *.test.ts
```

| Where | What |
|---|---|
| `src/pages/` | One component per address, listed in `App.tsx` |
| `src/components/` | What the pages are made of |
| `src/components/admin/` | The admin page, in its own file that only admins download |
| `src/hooks/` | Loading data, the signed-in user, the time |
| `src/api.ts` | Requests to the backend |
| `src/types.ts` | What the API returns, matching `dl_fantasy/schemas.py`. Admin-only types are in `components/admin/types.ts` |
