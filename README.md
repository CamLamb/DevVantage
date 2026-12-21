<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-dark.png">
    <img src="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-light.png" alt="DevVantage" height="96">
  </picture>
</h1>

A local, read-only dashboard of your team's GitHub repos. It runs on your machine with your own GitHub sign-in, and it never writes to GitHub.

```sh
gh auth login --scopes security_events
mkdir -p ~/.devvantage
cp devvantage.example.yaml ~/.devvantage/devvantage.yaml   # then edit it
uv run devvantage                                          # opens on http://127.0.0.1:8765/
```

The config lives in `~/.devvantage/`. To keep several configs, make one folder for each and pick it with `uv run devvantage --config-dir ~/work-config`.

Keep your real `devvantage.yaml` private, and don't publish the dashboard: it lists unpatched vulnerabilities.
