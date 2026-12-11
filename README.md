# Caimander

A minimal, read-only kanban dashboard for monitoring AI agents across projects.

## Setup

Requires Python 3.10 or later.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app
```

Open http://127.0.0.1:8000. The board refreshes every 30 seconds. Run tests
with `python -m unittest`.

## Data

The server reads `cards.json` on every request. To use another file, set
`CAIMANDER_DATA_FILE` to its path before starting the server. The file must be
a JSON array of objects containing `id`, `project`, `title`, `status`, and
`updated_at`; see the included sample. Status must be exactly `Backlog`,
`In progress`, `Waiting for approval`, or `Done`. `updated_at` is displayed as
provided; ISO 8601 timestamps are recommended. Changes to the file appear on
the next refresh. The dashboard does not edit the file.

The server masks common credential formats, labeled secrets, and long
token-like strings in every returned field. This is heuristic, not a guarantee
that every secret will be detected; do not put credentials in the data file.
The app has no authentication and is intended for local or trusted-network use.
