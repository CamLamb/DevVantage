<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-dark.png">
    <img src="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-light.png" alt="DevVantage" height="96">
  </picture>
</h1>

A local, read-only dashboard of your team's GitHub repos. For each repo it shows open Dependabot alerts against your SLA, the Python, Django and other package versions against your minimums, end-of-life dates, pull requests, CI and deploys. It runs on your machine with your own GitHub sign-in, and it never writes to GitHub.

## Quick start

```sh
uv tool install devvantage
gh auth login --scopes security_events
mkdir -p ~/.devvantage
curl -o ~/.devvantage/devvantage.yaml https://raw.githubusercontent.com/CamLamb/DevVantage/main/devvantage.example.yaml   # then edit it
uv tool run devvantage                                     # opens on http://127.0.0.1:8765/
```

To upgrade, run `uv tool upgrade devvantage`.

## GitHub sign-in

DevVantage uses the token from `gh auth token`, or the `GITHUB_TOKEN` environment variable. It needs these scopes:

- `repo`, to read private repos, pull requests, CI and deploys.
- `read:org`, to list an org or team's repos.
- `security_events`, to read Dependabot alerts.

`gh auth login` grants the first two by default, so `--scopes security_events` adds the third. Repos you can't read show a "No access" chip instead of breaking the page.

## Config

The config is `~/.devvantage/devvantage.yaml`. To use another folder, or to keep several configs, pass `--config-dir`:

```sh
uv tool run devvantage --config-dir ~/work-config
```

[`devvantage.example.yaml`](devvantage.example.yaml) lists every setting. Which repos to show is set by `discover:` rules, which you can combine:

```yaml
discover:
  - org: your-org                              # every repo in the org
  - {org: your-org, team: platform}            # only the team's repos
  - {user: your-login}                         # a user's repos
  - {org: your-org, topics: [web]}             # only repos with one of these topics
```

Archived repos and forks are left out. Use `exclude:` to hide others by name, and `projects:` to add a repo by hand.

## Development

To work on DevVantage itself, clone the repo and use `uv run devvantage` instead. See [CONTRIBUTING.md](CONTRIBUTING.md).

Keep your real `devvantage.yaml` private, and don't publish the dashboard: it lists unpatched vulnerabilities.
