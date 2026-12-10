# Conference Tracker: agent notes

- Package manager is uv. Add dependencies with `uv add`, never `uv pip install`.
- `data/venues/*.yaml` is the source of truth. Do not hand-edit CORE-owned fields
  (`name`, `acronym`, `for_codes`, `core`, ranks with `system: core`); the
  importer overwrites them. Everything else is hand-curated and must survive a
  re-import.
- Every deadline needs `source_url` and a `verified` date on its edition, and a
  due time with an explicit UTC offset (Anywhere on Earth is `-12:00`).
- Before finishing: `uv run pytest -q` and `uv run conftrack validate data/venues`.
- Work is tracked on GitHub Project #10 ("Personal Projects"), issues in this
  repo labelled `project:conference-tracker`. Put the card number in commits.
- Do not publish data, or make the repo public, until card #2 (data licenses)
  is closed. See `docs/adr/0001-data-sources-and-licensing.md`.
- Approvals, sign-offs, review notes and "who decided" go in `local/ledger.md`
  (gitignored), never in committed files. Public files state only the decision
  or the fact, with its source.
