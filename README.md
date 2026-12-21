<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-dark.png">
    <img src="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-light.png" alt="DevVantage" height="96">
  </picture>
</h1>

A local, read-only dashboard of your team's GitHub repos. It runs on your machine with your own GitHub sign-in, and it never writes to GitHub.

```sh
uv tool install devvantage
gh auth login --scopes security_events
mkdir -p ~/.devvantage
curl -o ~/.devvantage/devvantage.yaml https://raw.githubusercontent.com/CamLamb/DevVantage/main/devvantage.example.yaml   # then edit it
uv tool run devvantage                                     # opens on http://127.0.0.1:8765/
```

The config lives in `~/.devvantage/`. To keep several configs, make one folder for each and pick it with `uv tool run devvantage --config-dir ~/work-config`.

To upgrade, run `uv tool upgrade devvantage`.

To work on DevVantage itself, clone the repo and use `uv run devvantage` instead.

Keep your real `devvantage.yaml` private, and don't publish the dashboard: it lists unpatched vulnerabilities.
