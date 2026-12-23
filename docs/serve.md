# `devlens serve`: the local web UI

```bash
devlens serve                 # http://127.0.0.1:8484, opened in the browser
devlens serve --port 9000 --no-browser
```

The first page analyzes the same sources as `devlens analyze` (a folder, an `https://` address or a GitHub
`owner/repo`), one at a time, and keeps every report until you delete it. Analyzing the same place
again shows how its score changed. Each analysis opens in a dashboard: the health score, the main
numbers, the languages and the folders, the areas of the score and the most severe findings, with the
details of what you select. Ctrl+C stops the server, and any analysis in progress.

The first tab of the dashboard is the dependency graph: each file is a dot, grouped by folder, and a
line is an import. Scroll to zoom, drag to move, and colour the files by folder, by how often they
change (from the Git history) or by the layers of `devlens.toml`. In a project with more than 400
files each folder starts closed, as one dot; click it, or use the button in its details, to open it.
Click a file, or find it with the search box, to light its blast radius: every file that depends on
it, directly or not, so what a change there can reach. Its details show its imports, who changes it
and its functions by complexity.

The **treemap** shows the code as rectangles: each file of program or markup code is one, as large as
its lines of code, inside the box of its folder. It is coloured by the complexity of the most complex
function of the file, and can also be coloured by changes, by the worst finding or by language.
Click a folder to zoom into it and the trail above to come back; click a file to see its details.

The **matrix** has the folders of the graph in its rows and columns: a cell counts the imports from
the folder of the row to the folder of the column, darker for more, and the diagonal counts the
imports inside a folder. A red border marks imports that are part of an import cycle. Click a cell
to list which file imports which.

The **findings** tab has every finding, filtered by severity, area of the score, rule, folder and
text. The filters, and the tab, stay in the address of the page, so a link opens the same view.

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
- reports open in a browser sandbox, without access to the server;
- the pages run only their own scripts, and load nothing from the internet.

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
| `GET /api/analyses/{id}/portuguese` | Its sentences in Portuguese, `null` where there is no translation |
| `GET /api/rules` | What every rule means, in English and Portuguese |
