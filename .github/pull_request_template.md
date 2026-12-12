## What changes

<!-- One or two sentences: which venues or code, and why. -->

## Sources

<!-- For each venue changed, the page(s) you read the change on. -->

## Checklist

See `CONTRIBUTING.md` for each rule.

- [ ] Every deadline, edition, track, special issue, homepage and category I added or changed has a `source_url` and a `verified` date (a deadline may use its edition's).
- [ ] Every item I changed has its `verified` set to the day I checked its `source_url`.
- [ ] Every due time has an explicit UTC offset (Anywhere on Earth is `-12:00`).
- [ ] I did not edit CORE-owned fields (`name`, `acronym`, `for_codes`, `core`, ranks with `system: core`) of a venue from CORE.
- [ ] I copied no call-for-papers text; dates, links and labels are in my own words.
- [ ] `uv run pytest -q`, `node --test tests/js/*.test.mjs`, `uv run conftrack validate data/venues` and `uv run conftrack check-sources data/venues --base-ref origin/main` pass.
- [ ] I agree my data changes are published under CC BY-SA 3.0 and my code changes under MIT.
