# DevVantage

A local, read-only dashboard of your team's GitHub repos on one page: Dependabot alerts by severity, Python and package versions against your team's minimums, open pull requests and the latest CI run.

It runs on your own machine with your own GitHub sign-in. There is no hosting, no database and no shared token, and it never writes to GitHub.

> **Status:** v0.1, early. See the roadmap for what's next: package pages and end-of-life dates (v0.2), plugins and deploys (v0.3).

## Quick start

You need Python 3.11+ and the [GitHub CLI](https://cli.github.com/).

```sh
gh auth login --scopes repo,security_events
git clone https://github.com/CamLamb/DevVantage && cd devvantage
cp devvantage.example.yaml devvantage.yaml   # then edit it
uv run devvantage                            # or: poetry install && poetry run devvantage
```

It opens <http://127.0.0.1:8765/>. If something is missing, the page tells you what and how to fix it.

## Choosing repos

The simplest config is just an org:

```yaml
discover:
  - org: your-org
```

Narrow it to a team, a topic, or your own account, and combine as many as you like:

```yaml
discover:
  - org: your-org
    team: platform
  - user: your-github-login
  - org: your-org
    topics: [web]
exclude: [old-prototype]
```

Then add detail only where you want it. A `projects` entry with the same repo adds lockfile paths, environments, deploy repo and links:

```yaml
projects:
  - repo: your-org/web-portal
    lockfiles: [backend/poetry.lock]
    environments:
      - {name: Production, url: "https://example.com"}
```

See [`devvantage.example.yaml`](devvantage.example.yaml) for every option.

## What it reads

| What | From |
|---|---|
| Dependabot alerts | `GET /repos/{owner}/{repo}/dependabot/alerts?state=open` (needs the `security_events` scope and admin or security manager access) |
| Package versions | `poetry.lock` (Poetry 2+), `uv.lock`, `requirements*.txt` |
| Python version | `.python-version`, `requires-python` in `pyproject.toml`, `runtime.txt`, Dockerfile `FROM python:`, `.tool-versions` (first match wins; a disagreement is flagged) |
| Node version | `.nvmrc`, `.node-version`, `engines.node`, `.tool-versions`, Dockerfile `FROM node:` |
| Open PRs, latest CI | The pulls and Actions runs APIs |
| End-of-life and support dates | `https://endoflife.date/api/<product>.json`, cached for a day (`eol:` in the config maps names to products, or `eol: false` turns it off) |

A version is red when it is below your team minimum or past end of life, and amber when end of life is within 90 days. A release that only gets security fixes, or is behind the latest patch, gets a quiet note on its Project page. The strictest rule wins, and the tooltip says which rule applied.

```yaml
eol:                        # optional: python, node, django, wagtail, postgres, redis, opensearch are built in
  postgres: amazon-rds-postgresql   # point a name at another endoflife.date product
  wagtail: false                    # or skip one; `eol: false` turns the checks off
security_only: amber        # optional: show security-fixes-only releases amber (default: a quiet note)
```

GitHub responses are cached in memory for 5 minutes, endoflife.date for a day. **Refresh** fetches fresh data.

## Security

- It binds to `127.0.0.1` only, never `0.0.0.0`.
- Your token comes from `gh auth token` or `GITHUB_TOKEN` and stays in memory. It is never written to disk, logs or the page.
- It only reads. It never dismisses alerts, merges or writes anything.
- **Don't publish the output.** Which repos have open critical alerts is sensitive, even for public repos.
- Keep your real `devvantage.yaml` private. It's in `.gitignore` here.
- No telemetry. The only outbound calls are to GitHub and endoflife.date (which is sent only product names such as `python`).

## Development

```sh
uv sync
uv run pytest
```

## Licence

[MIT](LICENSE).
