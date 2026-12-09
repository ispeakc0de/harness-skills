#!/usr/bin/env python3
"""Post the CI scan summary as a GitHub pull request comment.

A missing token or a rejected request is printed and exits 0. The scan is
already stored; this comment must not fail the run.

Usage:
  pr_comment.py --repo REPO --pr N --scan scan.json --findings findings.json
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from _common import git_or_none, normalize_repo_url, unwrap_git_proxy

def comment_body(scan: dict, findings: dict) -> str:
    source = (scan.get("source") or {}).get("codeRepository") or {}
    rows = findings.get("findings") or []
    lines = [
        "Chaos risk scan `{}`".format(scan.get("identity") or ""),
        "",
        "Branch `{}`, commit `{}`, pull request {}.".format(
            source.get("branch") or "",
            (source.get("commitSHA") or "")[:8],
            source.get("pullRequestNumber") or "",
        ),
        "",
    ]
    if not rows:
        lines.append("No resilience findings.")
        return "\n".join(lines)
    lines.append("{} finding{}:".format(len(rows), "" if len(rows) == 1 else "s"))
    lines.append("")
    for finding in rows:
        locations = finding.get("codeLocations") or [{}]
        loc = locations[0]
        span = ""
        if loc.get("startLine"):
            span = " lines {}-{}".format(loc.get("startLine"), loc.get("endLine") or loc.get("startLine"))
        lines.append("- **{}** (`{}`) in `{}`{}.".format(
            finding.get("riskName") or finding.get("riskRuleId"),
            finding.get("riskRuleId") or "",
            loc.get("file") or finding.get("module") or ".",
            span,
        ))
    return "\n".join(lines)


def github_repo(repo_url: str):
    normalized = normalize_repo_url(repo_url) or ""
    host, _, path = normalized.partition("/")
    if host != "github.com" or "/" not in path:
        return None
    owner, _, name = path.partition("/")
    if not owner or not name:
        return None
    return owner, name


def proxy_base(repo: str):
    origin = git_or_none(repo, "remote", "get-url", "origin") or ""
    unwrapped = unwrap_git_proxy(origin)
    if unwrapped == origin:
        return None
    prefix = origin[: len(origin) - len(unwrapped)].rstrip("/")
    if not prefix:
        return None
    return prefix


def post(url: str, body: str, token: str) -> None:
    payload = json.dumps({"body": body}).encode("utf-8")
    headers = {"Accept": "application/vnd.github+json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer {}".format(token)
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--scan", required=True)
    parser.add_argument("--findings", required=True)
    args = parser.parse_args(argv)

    pr = args.pr.strip()
    if not pr.isdigit() or int(pr) <= 0:
        print("comment skipped: not a pull request scan")
        return 0
    with open(args.scan, encoding="utf-8") as handle:
        scan = json.load(handle)
    with open(args.findings, encoding="utf-8") as handle:
        findings = json.load(handle)
    source = (scan.get("source") or {}).get("codeRepository") or {}
    repo = github_repo(source.get("repoURL") or "")
    if repo is None:
        print("comment skipped: repo URL is not github.com/org/repo ({})".format(source.get("repoURL")))
        return 0
    owner, name = repo
    path = "/repos/{}/{}/issues/{}/comments".format(owner, name, pr)
    body = comment_body(scan, findings)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    targets = []
    if token:
        targets.append(("https://api.github.com" + path, token))
    broker = proxy_base(args.repo)
    if broker:
        targets.append((broker + "/api.github.com" + path, ""))
    if not targets:
        print("comment not posted: no GitHub token and origin is not the local git broker")
        return 0
    errors = []
    for url, auth in targets:
        try:
            post(url, body, auth)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append("{} ({})".format(url, exc))
            continue
        print("comment posted on {}/{}#{}".format(owner, name, pr))
        return 0
    print("comment not posted: {}".format("; ".join(errors)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
