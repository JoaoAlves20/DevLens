# `devlens serve`: the local web UI

```bash
devlens serve                 # http://127.0.0.1:8484, opened in the browser
devlens serve --port 9000 --no-browser
```

The page analyzes the same sources as `devlens analyze` (a folder, an `https://` address or a GitHub
`owner/repo`), one at a time, and keeps every report until you delete it. Analyzing the same place
again shows how its score changed. Ctrl+C stops the server, and any analysis in progress.

`devlens analyze` in the terminal is separate: its reports do not appear in the page.

## Where the analyses are

In one SQLite file, `analyses.db`, in the data folder of your system (`%LOCALAPPDATA%\devlens`,
`~/Library/Application Support/devlens` or `~/.local/share/devlens`); `DEVLENS_DATA_DIR` changes
it. It has only the reports, compressed (about 0.3 MB for a project as large as vite), never the
files of the project.

## Who can use it

The server can read any folder you can, so it only answers your own browser, on this computer:

- it listens on `127.0.0.1` only, and there is no option to change that;
- requests with another `Host`, or started by another site, are refused;
- reports open in a browser sandbox, without access to the server.

Other programs running on your computer with your user can call it, as they can already read your
files.

## API

What the page uses, for scripts. The schema is at `/openapi.json`. It may change before v1.0.

| Request | |
|---|---|
| `POST /api/jobs` | Start an analysis: `{"source": "owner/repo", "offline": false, "no_cache": false}` |
| `GET /api/jobs`, `GET /api/jobs/{id}` | `status` (`queued`, `running`, `cancelling`, `cancelled`, `done`, `failed`), `step`, `error` and `analysis_id` |
| `DELETE /api/jobs/{id}` | Cancel |
| `GET /api/analyses` | The saved analyses, newest first |
| `GET /api/analyses/{id}` | The report ([format](report-format.md)) |
| `GET /api/analyses/{id}/report.{html,json,md,sarif}` | The report as a file |
| `DELETE /api/analyses/{id}` | Delete it |
