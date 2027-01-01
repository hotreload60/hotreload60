#!/usr/bin/env python3
"""Generate GitHub stats cards (SVG) for the profile README.

Runs in GitHub Actions with GITHUB_TOKEN and writes into assets/stats/.
Only public data is read, so it needs no personal token.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from html import escape

USER = os.environ.get("STATS_USER", "hotreload60")
PINS = [p for p in os.environ.get("STATS_PINS", "").split(",") if p]
OUT = os.environ.get("STATS_OUT", "assets/stats")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("STATS_README", "README.md")

BG, BORDER, TITLE, TEXT, ICON, MUTED = "#1a1b27", "#2a2e42", "#70a5fd", "#38bdae", "#bf91f3", "#a9b1d6"
FONT = "font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Sans-Serif"


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.load(resp)
    if body.get("errors"):
        sys.exit(f"GraphQL error: {body['errors']}")
    return body["data"]


def fetch_user():
    repos, cursor = [], None
    while True:
        data = gql(
            """query($login:String!,$cursor:String){user(login:$login){
              name login
              contributionsCollection{totalCommitContributions restrictedContributionsCount}
              pullRequests{totalCount} issues{totalCount}
              repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
              repositories(first:100,after:$cursor,ownerAffiliations:OWNER,isFork:false){
                totalCount pageInfo{hasNextPage endCursor}
                nodes{stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){
                  edges{size node{name color}}}}}}}""",
            login=USER,
            cursor=cursor,
        )
        user = data["user"]
        page = user["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return user, repos
        cursor = page["pageInfo"]["endCursor"]


def card(width, height, title, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect x="0.5" y="0.5" rx="6" width="{width-1}" height="{height-1}" fill="{BG}" stroke="{BORDER}"/>'
        f'<text x="25" y="35" fill="{TITLE}" style="{FONT};font-size:18px;font-weight:600">{escape(title)}</text>'
        f"{body}</svg>"
    )


def fmt(n):
    return f"{n/1000:.1f}k" if n >= 1000 else str(n)


def stats_svg(user, repos):
    cc = user["contributionsCollection"]
    rows = [
        ("Total stars", sum(r["stargazerCount"] for r in repos)),
        ("Commits (last 12 months)", cc["totalCommitContributions"] + cc["restrictedContributionsCount"]),
        ("Pull requests", user["pullRequests"]["totalCount"]),
        ("Issues", user["issues"]["totalCount"]),
        ("Contributed to", user["repositoriesContributedTo"]["totalCount"]),
        ("Public repositories", user["repositories"]["totalCount"]),
    ]
    body = ""
    for i, (label, value) in enumerate(rows):
        y = 70 + i * 25
        body += (
            f'<circle cx="32" cy="{y-5}" r="4" fill="{ICON}"/>'
            f'<text x="45" y="{y}" fill="{MUTED}" style="{FONT};font-size:14px">{escape(label)}:</text>'
            f'<text x="330" y="{y}" fill="{TEXT}" text-anchor="end" style="{FONT};font-size:14px;font-weight:700">{fmt(value)}</text>'
        )
    name = os.environ.get("STATS_NAME") or user["name"] or user["login"]
    return card(360, 225, f"{name}'s GitHub Stats", body)


def langs_svg(repos, count=6):
    totals = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            n = e["node"]
            t = totals.setdefault(n["name"], [0, n["color"] or "#858585"])
            t[0] += e["size"]
    top = sorted(totals.items(), key=lambda kv: -kv[1][0])[:count]
    total = sum(v[0] for _, v in top) or 1
    width, bar_w = 360, 310
    body, x = f'<clipPath id="bar"><rect x="25" y="55" width="{bar_w}" height="8" rx="4"/></clipPath><g clip-path="url(#bar)">', 25.0
    for _, (size, color) in top:
        w = bar_w * size / total
        body += f'<rect x="{x:.2f}" y="55" width="{w:.2f}" height="8" fill="{color}"/>'
        x += w
    body += "</g>"
    for i, (lang, (size, color)) in enumerate(top):
        cx, cy = 25 + (i % 2) * 160, 90 + (i // 2) * 25
        body += (
            f'<circle cx="{cx+5}" cy="{cy-4}" r="5" fill="{color}"/>'
            f'<text x="{cx+16}" y="{cy}" fill="{MUTED}" style="{FONT};font-size:13px">{escape(lang)} {100*size/total:.1f}%</text>'
        )
    return card(width, 90 + ((len(top) + 1) // 2) * 25 + 10, "Most Used Languages", body)


def wrap(text, limit=52, lines=2):
    out, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > limit:
            out.append(cur)
            cur = word
            if len(out) == lines:
                break
        else:
            cur = f"{cur} {word}".strip()
    else:
        out.append(cur)
    if len(out) > lines or (len(out) == lines and cur not in out):
        out = out[:lines]
        out[-1] = out[-1].rstrip(".,") + "…"
    return out


def pin_svg(owner, name):
    r = gql(
        """query($o:String!,$n:String!){repository(owner:$o,name:$n){
          name description stargazerCount forkCount primaryLanguage{name color}}}""",
        o=owner,
        n=name,
    )["repository"]
    body = ""
    for i, line in enumerate(wrap(r["description"] or "No description provided.")):
        body += f'<text x="25" y="{62 + i*18}" fill="{MUTED}" style="{FONT};font-size:13px">{escape(line)}</text>'
    x = 25
    if r["primaryLanguage"]:
        lang = r["primaryLanguage"]
        body += f'<circle cx="{x+6}" cy="114" r="6" fill="{lang["color"] or "#858585"}"/>'
        body += f'<text x="{x+18}" y="119" fill="{MUTED}" style="{FONT};font-size:13px">{escape(lang["name"])}</text>'
        x += 30 + 8 * len(lang["name"])
    body += f'<text x="{x}" y="119" fill="{MUTED}" style="{FONT};font-size:13px">★ {fmt(r["stargazerCount"])}</text>'
    body += f'<text x="{x+55}" y="119" fill="{MUTED}" style="{FONT};font-size:13px">⑂ {fmt(r["forkCount"])}</text>'
    return card(400, 140, r["name"], body)


def main():
    os.makedirs(OUT, exist_ok=True)
    user, repos = fetch_user()
    files = {"stats.svg": stats_svg(user, repos), "top-langs.svg": langs_svg(repos)}
    for pin in PINS:
        owner, name = pin.split("/")
        files[f"repo-{name}.svg"] = pin_svg(owner, name)
    for fname, svg in files.items():
        with open(os.path.join(OUT, fname), "w", encoding="utf-8") as fh:
            fh.write(svg)
        print("wrote", fname)
    bust_cache(files)


def bust_cache(files):
    """Give each card link in the README a version from its content.

    Browsers and GitHub cache images by URL, so a new version makes the
    profile show a changed card right away instead of a stale copy.
    """
    if not os.path.exists(README):
        return
    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    for fname, svg in files.items():
        version = hashlib.sha1(svg.encode()).hexdigest()[:8]
        pattern = re.escape(f"{OUT}/{fname}") + r"(\?v=\w+)?"
        text = re.sub(pattern, f"{OUT}/{fname}?v={version}", text)
    with open(README, "w", encoding="utf-8") as fh:
        fh.write(text)


if __name__ == "__main__":
    main()
