"""HTML fragments returned to the HTMX page. Every value from GitHub or config is escaped."""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from devvantage.config import Config
from devvantage.models import SEVERITIES, Project, ProjectReport, VersionStatus


def e(value: object) -> str:
    return escape("" if value is None else str(value), quote=True)


def _project_url(name: str) -> str:
    return f"/project/{quote(name, safe='')}"


def _nav(href_fragment: str, href_page: str, text: str, cls: str = "") -> str:
    return (
        f'<a class="{cls}" href="{e(href_page)}" hx-get="{e(href_fragment)}" '
        f'hx-target="#main" hx-push-url="{e(href_page)}">{text}</a>'
    )


def project_link(name: str) -> str:
    url = _project_url(name)
    return _nav(f"/f{url}", url, e(name))


def safe_url(url: str) -> str:
    """Only http(s) links reach an href."""
    return url if url.startswith(("https://", "http://")) else "#"


def ext_link(url: str, text: str, cls: str = "") -> str:
    return f'<a class="{cls}" href="{e(safe_url(url))}" target="_blank" rel="noopener">{e(text)}</a>'


def fill_template(template: str, project: Project) -> str:
    values = {
        "service": project.datadog_service or project.name,
        "repo": project.short_repo,
        "name": project.name,
    }
    out = template
    for k, v in values.items():
        out = out.replace("{" + k + "}", quote(v, safe=""))
    return out


# Pieces --------------------------------------------------------------------


def counts(report: ProjectReport) -> str:
    if report.alerts_error:
        return f'<td colspan="4" class="muted" title="{e(report.alerts_error)}">No access</td>'
    cells = []
    for s in SEVERITIES:
        n = report.count(s)
        cells.append(f'<td class="num"><span class="sev {s if n else "zero"}">{n}</span></td>')
    return "".join(cells)


def version_chip(v: VersionStatus) -> str:
    label = f"{v.version.name} {v.version.value}"
    tip = f"{v.reason}. Read from {v.version.source}"
    return f'<span class="chip {v.level}" title="{e(tip)}">{e(label)}</span>'


def team_links(config: Config) -> str:
    if not config.team_links:
        return ""
    links = "".join(f"<li>{ext_link(l.url, l.name)}</li>" for l in config.team_links)
    return f'<ul class="team-links">{links}</ul>'


def summary_cards(reports: list[ProjectReport]) -> str:
    labels = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}
    cards = []
    for s in SEVERITIES:
        n = sum(r.count(s) for r in reports)
        cards.append(f'<div class="card {s if n else ""}"><b>{n}</b><span>{labels[s]}</span></div>')
    below = sum(r.below_minimum for r in reports)
    cards.append(f'<div class="card {"bad" if below else ""}"><b>{below}</b><span>Below minimum version</span></div>')
    return f'<div class="cards">{"".join(cards)}</div>'


# Screens -------------------------------------------------------------------


def warnings(errors: list[str]) -> str:
    if not errors:
        return ""
    return '<div class="warning">' + "".join(f"<p>{e(x)}</p>" for x in errors) + "</div>"


def home(config: Config, reports: list[ProjectReport], errors: list[str] | None = None) -> str:
    if not reports:
        return warnings(errors or []) + (
            '<section class="empty"><h2>No projects yet</h2>'
            f"<p>Add <code>discover: {{org: your-org}}</code> or a <code>projects:</code> list to "
            f"<code>{e(config.path)}</code>. The page picks up changes on the next refresh.</p></section>"
        )
    rows = []
    for r in reports:
        versions = "".join(version_chip(v) for v in r.versions) or '<span class="muted">None found</span>'
        if r.versions_error:
            versions = f'<span class="muted">{e(r.versions_error)}</span>'
        rows.append(
            f"<tr><td>{project_link(r.project.name)}"
            f'<div class="muted small">{e(r.project.repo)}</div></td>'
            f"{counts(r)}<td>{versions}</td></tr>"
        )
    return (
        f"{warnings(errors or [])}{team_links(config)}{summary_cards(reports)}"
        '<h2>Projects</h2><p class="muted small">Most urgent first: critical, then high alerts, then versions below the team minimum.</p>'
        '<div class="scroll"><table class="projects"><thead><tr><th>Project</th>'
        '<th class="num" title="Critical">C</th><th class="num" title="High">H</th>'
        '<th class="num" title="Medium">M</th><th class="num" title="Low">L</th>'
        f"<th>Versions</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def picker(projects: list[Project], current: str) -> str:
    options = "".join(
        f'<option value="{e(_project_url(p.name))}"{" selected" if p.name == current else ""}>{e(p.name)}</option>'
        for p in sorted(projects, key=lambda p: p.name.lower())
    )
    return (
        '<label class="picker"><span class="sr">Project</span>'
        '<select id="project-picker" name="project">'
        f"{options}</select></label>"
    )


def _status_card(title: str, value: str, sub: str, url: str | None, level: str = "") -> str:
    body = f"<span>{e(title)}</span><b>{value}</b><small>{sub}</small>"
    if url:
        return f'<a class="status {level}" href="{e(safe_url(url))}" target="_blank" rel="noopener">{body}</a>'
    return f'<div class="status {level}">{body}</div>'


def _ago(days: int) -> str:
    return "today" if days == 0 else ("1 day" if days == 1 else f"{days} days")


def _panel(url: str, label: str) -> str:
    """A placeholder that HTMX swaps for the real panel once the shell is on screen."""
    return (
        f'<div class="panel" hx-get="{e(url)}" hx-trigger="load" hx-swap="outerHTML">'
        f'<p class="muted loading">Loading {e(label)}…</p></div>'
    )


def project_shell(config: Config, p: Project, projects: list[Project]) -> str:
    """The Project page with no GitHub calls: head and sidebar now, panels lazily."""
    gh_url = f"https://github.com/{p.repo}"
    pills = "".join(ext_link(env.url, env.name, "pill") for env in p.environments)
    chips = ext_link(gh_url, p.repo, "repo-chip")
    if p.deploy_repo:
        chips += ext_link(f"https://github.com/{p.deploy_repo}", p.deploy_repo, "repo-chip")
    base = f"/f{_project_url(p.name)}"
    side = [("GitHub", [(p.repo, gh_url)] + ([(p.deploy_repo, f"https://github.com/{p.deploy_repo}")] if p.deploy_repo else []))]
    dd = [(k.replace("datadog_", "").replace("_", " ").capitalize(), fill_template(t, p))
          for k, t in config.link_templates.items() if k.startswith("datadog")]
    if dd:
        side.append(("Datadog", dd))
    if p.links:
        side.append(("Docs", [(l.name, l.url) for l in p.links]))
    sidebar = "".join(
        f"<h3>{e(title)}</h3><ul>" + "".join(f"<li>{ext_link(u, n)}</li>" for n, u in items) + "</ul>"
        for title, items in side
    )
    return (
        f'<div class="detail-head">{picker(projects, p.name)}<div class="title"><h2>{e(p.name)}</h2>'
        f'<div class="chips">{chips}</div></div><div class="pills">{pills}</div></div>'
        f'{_panel(base + "/status", "status")}'
        '<div class="detail"><div class="main-col">'
        f"<section><h3>Dependabot alerts</h3>{_panel(base + '/alerts', 'alerts')}</section>"
        f"<section><h3>Versions</h3>{_panel(base + '/versions', 'versions')}</section>"
        f"<section><h3>Open pull requests</h3>{_panel(base + '/pulls', 'pull requests')}</section>"
        f'</div><aside class="side">{sidebar}</aside></div>'
    )


def panel_status(report: ProjectReport) -> str:
    p = report.project
    gh_url = f"https://github.com/{p.repo}"
    if report.alerts_error:
        dep_card = _status_card("Dependabot alerts", "?", e(report.alerts_error), f"{gh_url}/security/dependabot", "warn")
    else:
        n = len(report.alerts)
        level = "critical" if report.count("critical") else ("high" if report.count("high") else "")
        parts = ", ".join(f"{report.count(s)} {s}" for s in SEVERITIES if report.count(s)) or "None open"
        dep_card = _status_card("Dependabot alerts", str(n), e(parts), f"{gh_url}/security/dependabot", level)
    deploy_card = _status_card("Last prod deploy", "–", "Not configured (coming in v0.3)", None)
    if report.ci:
        ci = report.ci
        result = ci.conclusion or ci.status
        level = "ok" if ci.conclusion == "success" else ("bad" if ci.conclusion in ("failure", "timed_out") else "")
        ci_card = _status_card(
            f"Latest CI on {ci.branch}", e(result.replace("_", " ").capitalize()),
            f"{e(ci.name)}, {ci.created_at:%d %b %Y}", ci.url, level,
        )
    else:
        ci_card = _status_card("Latest CI", "–", "No workflow runs found", f"{gh_url}/actions")
    return f'<div class="statuses">{dep_card}{deploy_card}{ci_card}</div>'


def panel_alerts(report: ProjectReport) -> str:
    p = report.project
    if report.alerts_error:
        return f'<p class="muted">{e(report.alerts_error)}</p>'
    if not report.alerts:
        return '<p class="muted">No open alerts.</p>'
    sev_chips = "".join(
        f'<span class="sev {s}">{report.count(s)} {s}</span>' for s in SEVERITIES if report.count(s)
    )
    rows = "".join(
        f'<tr><td><span class="sev {a.severity}">{e(a.severity)}</span></td>'
        f"<td>{e(a.package)}<div class='muted small'>{e(a.ecosystem)}</div></td>"
        f"<td>{ext_link(a.url, a.advisory or 'Advisory')}<div class='muted small'>{e(a.summary)}</div></td>"
        f"<td>{e(p.short_repo)}</td><td class='num'>{a.days_open}</td>"
        f"<td class='{'bad' if a.over_sla else 'muted'}'>"
        f"{'Over by ' + str(a.days_open - a.sla_days) + ' days' if a.over_sla else (str(a.sla_days) + ' days' if a.sla_days else '–')}</td></tr>"
        for a in report.alerts
    )
    return (
        f'<div class="sev-row">{sev_chips}</div><div class="scroll"><table class="stack"><thead><tr>'
        "<th>Severity</th><th>Package</th><th>Advisory</th><th>Repo</th><th class='num'>Days open</th><th>SLA</th>"
        f"</tr></thead><tbody>{rows}</tbody></table></div>"
    )


def panel_versions(report: ProjectReport) -> str:
    if report.versions_error:
        return f'<p class="muted">{e(report.versions_error)}</p>'
    if not report.versions:
        return '<p class="muted">No versions found. Add packages under <code>watch.pypi</code> or set <code>lockfiles</code> for this project.</p>'
    labels = {"ok": "OK", "warn": "Check", "bad": "Below minimum", "unknown": "–"}
    rows = "".join(
        f"<tr><td>{e(v.version.name)}</td><td>{e(v.version.value)}</td><td>{e(v.minimum or '–')}</td>"
        f'<td><span class="chip {v.level}" title="{e(v.reason)}">{labels[v.level]}</span></td>'
        f"<td class='muted'>{e(v.version.source)}</td></tr>"
        for v in report.versions
    )
    return (
        '<div class="scroll"><table class="stack"><thead><tr><th>Component</th><th>Version</th><th>Minimum</th>'
        f"<th>Status</th><th>Read from</th></tr></thead><tbody>{rows}</tbody></table></div>"
    )


def panel_pulls(report: ProjectReport) -> str:
    if report.pulls is None:
        return f'<p class="muted">Could not load pull requests: {e(report.pulls_error or "unknown error")}</p>'
    if not report.pulls:
        return '<p class="muted">No open pull requests.</p>'
    return '<ul class="prs">' + "".join(
        f"<li>{ext_link(pr.url, f'#{pr.number} {pr.title}')}"
        f"<span class='muted small'>{e(pr.author)} · {_ago(pr.days_open)}{' · draft' if pr.draft else ''}</span></li>"
        for pr in report.pulls
    ) + "</ul>"


def project(config: Config, report: ProjectReport, projects: list[Project]) -> str:
    """The whole Project page in one go, with every panel filled. Used by tests and exports."""
    shell = project_shell(config, report.project, projects)
    base = f"/f{_project_url(report.project.name)}"
    for part, html in (
        ("status", panel_status(report)),
        ("alerts", panel_alerts(report)),
        ("versions", panel_versions(report)),
        ("pulls", panel_pulls(report)),
    ):
        start = shell.index(f'<div class="panel" hx-get="{e(base + "/" + part)}"')
        stop = shell.index("</div>", start) + len("</div>")
        shell = shell[:start] + html + shell[stop:]
    return shell


def not_found(name: str) -> str:
    return f'<section class="empty"><h2>No project called {e(name)}</h2><p>Check the name in your config.</p></section>'


def setup(checks: list[tuple[str, bool, str]], config_path: str) -> str:
    items = "".join(
        f'<li class="{"ok" if ok else "bad"}"><b>{e(name)}</b><span>{e(detail)}</span></li>' for name, ok, detail in checks
    )
    cp = e(config_path)
    steps = [
        ("Install the GitHub CLI and sign in", "gh auth login --scopes repo,security_events"),
        ("Copy the example config and list your projects", f"cp devvantage.example.yaml {cp}"),
        ("Install DevVantage", "uv sync        # or: poetry install"),
        ("Start it", "uv run devvantage        # or: poetry run devvantage"),
    ]
    step_html = "".join(
        f"<li><b>{e(t)}</b><div class='copy'><pre><code>{e(c)}</code></pre>"
        f"<button type='button' class='copy-btn'>Copy</button></div></li>"
        for t, c in steps
    )
    return (
        '<section class="setup"><h2>Let’s get you set up</h2>'
        f'<p class="muted">DevVantage checked a few things before loading your projects.</p><ul class="checks">{items}</ul>'
        f'<h3>Setup steps</h3><ol class="steps">{step_html}</ol>'
        '<button type="button" class="primary" hx-get="/f/home" hx-target="#main">Check again</button>'
        "<details><summary>Use a token instead of the GitHub CLI</summary>"
        "<p>Create a fine-grained personal access token with read access to Contents, Metadata, Pull requests, "
        "Actions and Dependabot alerts on your team’s repos, then start DevVantage with it in the environment:</p>"
        "<pre><code>GITHUB_TOKEN=… uv run devvantage</code></pre>"
        "<p class='muted small'>The token is only kept in memory. It is never written to disk, logs or the page.</p></details>"
        "</section>"
    )
