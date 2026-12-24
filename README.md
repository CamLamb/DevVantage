<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-dark.png">
    <img src="https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/logo-light.png" alt="DevVantage" height="96">
  </picture>
</h1>

A local, read-only dashboard of your team's GitHub repos. For each repo it shows open Dependabot alerts against your SLA, the Python, Django and other package versions against your minimums, end-of-life dates, pull requests and CI. It runs on your machine with your own GitHub sign-in, and it never writes to GitHub.

![The Home page: repos grouped, with Dependabot counts, releases and versions against your minimums](https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/screenshot-home.png)

![A Project page: alerts against your SLA, versions, pull requests, code owners, deployments and links](https://raw.githubusercontent.com/CamLamb/DevVantage/main/docs/screenshot-project.png)

*Example data: the repos and people shown are made up.*

## Quick start

```sh
uv tool install devvantage
gh auth login --scopes security_events
uv tool run devvantage init  # creates ~/.devvantage/devvantage.yaml to edit
uv tool run devvantage       # opens on http://127.0.0.1:8765/
```

To upgrade, run `uv tool upgrade devvantage`.

## GitHub sign-in

DevVantage uses the token from `gh auth token`, or the `GITHUB_TOKEN` environment variable. It needs these scopes:

- `repo`, to read private repos, pull requests and CI.
- `read:org`, to list an org or team's repos.
- `security_events`, to read Dependabot alerts.

`gh auth login` grants the first two by default, so `--scopes security_events` adds the third. Repos you can't read show a "No access" chip instead of breaking the page.

## Config

The config is `~/.devvantage/devvantage.yaml`. To use another folder, or to keep several configs, pass `--config-dir`:

```sh
uv tool run devvantage --config-dir ~/work-config
```

`uv tool run devvantage init` copies [`devvantage.example.yaml`](src/devvantage/devvantage.example.yaml), a complete starting point, to your config folder (it never overwrites an existing file). Every setting is optional except `discover:` or `projects:`, and edits show on the next page refresh. Copy what you need. Lines starting with `# ` are optional: remove the `# ` to use one.

```yaml
# Which repos to show. Rules are combined. Archived repos and forks are left out.
discover:
  - org: your-org                       # every repo in the org
  - {org: your-org, team: platform}     # only the team's repos
  - {org: your-org, topics: [web]}      # only repos with one of these topics
  - {user: your-login}                  # a user's repos

exclude: [old-prototype]                # repo names to leave out

projects:                               # repos to add by hand
  - repo: other-org/web-portal
    environments:                       # shown as a pill beside the Project title
      production: https://portal.your-org.com

groups:                                 # subheadings on the Home page
  Platform: [web-portal, api]           # short names, or owner/name
  Internal tools:                       # or a mapping, to hide features or add links for the group
    repos: [admin, scripts]             # repos in no group go under "Other"
    hide: [release, code, secrets]
    links:                              # Project-page links for this group's repos only
      Docs:
        Runbook: "https://wiki.your-org.com/internal-tools"

links:                                  # a Links card on each Project page
  Datadog:                              # group heading
    Service dashboard: "https://app.datadoghq.com/dashboard/lists?q={name}"
    datadog: {url: "https://app.datadoghq.com/services/{name}", pill: true}   # a chip beside the title
  Docs:
    Wiki: "https://your-org.atlassian.net/wiki/search?text={name}"

team_links:                             # a Links card on Home, not tied to a project
  Team:
    Runbook: "https://wiki.your-org.com/runbook"

watch: [django, wagtail]                # packages to show on every row
minimums:                               # anything older is flagged red
  python: "3.12"
  django: "5.2"

# eol: false                              # turn endoflife.date off
# security_only: amber                    # also flag releases that only get security fixes

# deployments: true                       # latest deployment per environment on each Project page
# hide: [release, secrets]                # features to leave out everywhere

sla_days: {critical: 7, high: 30, medium: 90, low: 180}   # days a Dependabot alert may stay open
```

Under `links:`, each group holds `label: url` pairs. `{name}` becomes the repo name, `{owner}` the owner and `{repo}` both (`owner/name`), so one template gives a link for every project. URLs must start with `https://` or `http://`.

`{sha}` is the full sha of the latest commit on the project's default branch, for links to a build, a commit page or a deploy of exactly that code. It works in links and `vars:` on the Project page only (Home's `team_links:` are fixed URLs). It is fetched only if something uses it, and a link that uses it is left out if the sha can't be read (empty repo, no access). A `vars:` entry named `sha` overrides it.

```yaml
links:
  Build:
    Latest commit: "https://github.com/{repo}/commit/{sha}"
```

To add links for one project only, put the same `links:` under that project in `projects:`. They show in the same Links card, and a group name used in both holds both sets of links (the project's wins if a label repeats):

```yaml
projects:
  - repo: your-org/web-portal
    links:
      Docs:
        Runbook: "https://wiki.your-org.com/web-portal"
```

To add links for one group only, put `links:` inside the group (written as `repos:` plus `links:`, as in the config above). Its repos show them on their Project page, in the same format and with the same placeholders. A repo's links are the top-level ones, then its group's, then its own, and if the same group heading and label appear in more than one, the later one wins, so a link shows once. Home's `team_links:` is unchanged.

For a placeholder that is usually the repo name but not always, define your own under `vars:`. The shared value is the fallback, and a project can override it with its own `vars:`. Use `{service}` in any link, shared or the project's own. Values can use `{name}`, `{owner}`, `{repo}` and any variable defined above them, so one can follow another (quote the value). A link that uses a variable with no value for that project is a config error, so give it a fallback:

```yaml
vars:
  service: "{name}"          # fallback: the repo name
  dashboard: "{service}-dash"   # follows each project's `service`
projects:
  - repo: your-org/payments-api
    vars: {service: payments}   # this project's own value
```

To show a link as a small chip beside the Project title (after the repo link) instead of in the Links card, write it as `{url: "...", pill: true}`. Use it for the one or two links you want in view without scrolling. A group with only pills doesn't appear in the card.

`team_links:` takes the same groups of `label: url` pairs, but the URLs are fixed (no `{name}` placeholders) and the card appears on Home, for links the whole team uses. Only the card is supported, so `pill: true` is ignored there.

`deployments: true` adds Deployment cards to each Project page: the latest deployment of each environment from GitHub's Deployments API, with its date, how many days ago, and its ref (linked to the commit). It is off unless you turn it on.

Under a project, `environments:` maps an environment name to its web address (e.g. `production: https://portal.your-org.com`). Each one shows as a pill beside the Project title, with or without `deployments: true`. With it on, its card has a Site link there too; use the environment's name as GitHub spells it. When a project lists `environments:`, the cards show only those, in that order (one with no deployment says so); without it, every environment is shown. Addresses must start with `https://` or `http://`.

`hide:` leaves features out of the pages, and DevVantage stops asking GitHub for them, which saves API calls. Everything is shown by default. The names are `release`, `code`, `secrets`, `pulls`, `codeowners`, `ci` and `deployments` (which only matters with `deployments: true`), plus `python` or any `watch:` package to drop its version. Dependabot alerts and the repo name can't be hidden. On Home, a column disappears when every repo under that owner hides it; if only some do, those repos show a hatched cell, and the group's row says which features it doesn't show. `hide:` also works inside a group (written as `repos:` plus `hide:`, as above) and inside a `projects:` entry. A repo hides the top-level names, its group's and its own, added together. An unknown name is a config error.

Python's version comes from `pyproject.toml` (`requires-python`), else `.python-version`, else `.tool-versions`. Package versions come from GitHub's dependency graph.

## Copy a page

Every page has a **Copy as** button next to its title. It copies the page you are looking at, starting with a line that says when the GitHub data is from.

- **Confluence**: tables, headings and links paste as real Confluence content. Confluence drops colour on paste, so 🔴 (red) and 🟡 (amber) markers in the cells carry it instead.
- **Markdown**: plain text with the same markers, for GitHub, chat or Notion.
- **PNG image**: the whole page as a picture, with no button. It appears only with the optional `png` extra (see [Export as PNG](#export-as-png)); a few seconds on Home.

The Home page shows vulnerability counts. Pasting it into Confluence shares them with everyone who can read that page. Nothing is kept on disk.

## Export as PNG

Save the Home page as an image. It needs the optional `png` extra, which pulls in [Playwright](https://playwright.dev/python/), and a Chromium for Playwright to drive. Install both once.

**Installed with `uv tool`:**

```sh
uv tool install 'devvantage[png]'
uv tool run --from 'devvantage[png]' playwright install chromium
```

**In a checkout of this repo:** `uv sync` already includes Playwright, so there is no `--extra png`. Run `uv run playwright install chromium` once, and put `uv run` before the commands below.

Then:

```sh
uv tool run devvantage export home.png         # save the image
uv tool run devvantage export --copy           # copy it to the clipboard, saving no file
uv tool run devvantage export home.png --copy  # save it and copy it
```

`--config-dir` works as usual. The command writes only the file you name (none with `--copy` alone) and publishes nothing. `--copy` needs `wl-copy` or `xclip` on Linux; macOS and Windows need nothing extra.

## Development

To work on DevVantage itself, clone the repo and use `uv run devvantage` instead. See [CONTRIBUTING.md](CONTRIBUTING.md).

Keep your real `devvantage.yaml` private, and don't publish the dashboard: it lists unpatched vulnerabilities.
