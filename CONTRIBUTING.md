# Contributing to DevVantage

Standards are enforced by tools. If CI is green, the mechanical rules are met.

## Before you push

```sh
uv sync
uv run ruff check --fix   # lint
uv run ruff format        # format
uv run ty check           # types
uv run djlint --reformat src/devvantage/templates   # HTML templates
npx prettier@3 --write src/devvantage/static        # CSS (needs Node)
uv run pytest             # tests
```

CI runs the same checks and blocks the PR if any fail.

## Rules

- Keep the code as small as possible. Don't add types or layers the feature
  doesn't need.
- Don't loosen the Ruff or ty config in a feature PR. Change it in its own PR
  and say why.
- No blanket `# noqa` or `# type: ignore`. Name the rule and give a reason:
  `# noqa: F401 - re-exported`.
- No leading underscore on module-level functions: drop it, or move the
  function to a `services/` module. An underscore is fine on internal state
  and on methods that are internal steps of their class. Methods that
  subclasses are meant to override (such as `get_context`) are public API,
  so no underscore.
- Tests use `FakeGitHub` from `tests/conftest.py`, never the real API.
- DevVantage is read-only and local: GET-only HTTPS calls to GitHub and endoflife.date only, never log
  or store the token, escape all HTML.

## Pull requests

- Small PRs about one thing. Screen changes include 1440 px and 390 px
  screenshots in the PR description, cropped or outlined so a reader sees at a
  glance which part of the page changed. Host them on the `screenshots` branch
  (images only, `pr-N/`), never in the PR branch.
- The tech lead reviews every PR first. Only ready PRs go to the maintainer.
