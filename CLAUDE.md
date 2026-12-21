# DevVantage: notes for AI developers

Follow [CONTRIBUTING.md](CONTRIBUTING.md). It is the code standard for this repo.

Before you push, all of these must pass:

```sh
uv run ruff check --fix && uv run ruff format && uv run ty check && uv run pytest
```

- Never weaken the Ruff or ty config in `pyproject.toml` to make a check pass.
  Fix the code, or add a narrow suppression with the rule code and a reason.
- Full type annotations on everything in `src/` (Ruff `ANN`), but keep the code
  as small as possible: no types or layers the feature doesn't need.
- The app is read-only and local: GET-only HTTPS calls to GitHub and endoflife.date only, never log the
  token, escape all HTML.
- Tests use `FakeGitHub` from `tests/conftest.py`, never the real API.
