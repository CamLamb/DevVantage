# DevVantage

A local, read-only dashboard of your team's GitHub repos. It runs on your machine with your own GitHub sign-in, and it never writes to GitHub.

```sh
gh auth login --scopes security_events
cp devvantage.example.yaml devvantage.yaml   # then edit it
uv run devvantage                            # opens on http://127.0.0.1:8765/
```

Keep your real `devvantage.yaml` private, and don't publish the dashboard: it lists unpatched vulnerabilities.
