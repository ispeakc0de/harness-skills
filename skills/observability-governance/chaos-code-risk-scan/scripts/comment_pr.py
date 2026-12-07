#!/usr/bin/env python3
"""Post a pull request comment using the CI clone credentials.

Reads DRONE_REPO_LINK, DRONE_PULL_REQUEST, DRONE_NETRC_USERNAME and
DRONE_NETRC_PASSWORD. A missing pull request, an unknown host, or a failed
request is printed and exits 0 so the scan is left in place.

  comment_pr.py --body-file SUMMARY.md
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional, Tuple


def _split_repo(repo_link: str) -> Tuple[str, list]:
    parsed = urllib.parse.urlparse(repo_link.strip())
    host = (parsed.hostname or "").lower()
    path = parsed.path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return host, [part for part in path.split("/") if part]


def comment_request(repo_link: str, pull_request: str, body: str) -> Tuple[str, dict]:
    """comment_request returns the POST url and JSON body for this repository."""
    host, parts = _split_repo(repo_link)
    if host in ("github.com", "www.github.com") and len(parts) >= 2:
        owner, repo = parts[0], parts[1]
        url = "https://api.github.com/repos/{}/{}/issues/{}/comments".format(owner, repo, pull_request)
        return url, {"body": body}
    if "gitlab" in host and parts:
        project = urllib.parse.quote("/".join(parts), safe="")
        url = "https://{}/api/v4/projects/{}/merge_requests/{}/notes".format(host, project, pull_request)
        return url, {"body": body}
    if host in ("bitbucket.org", "www.bitbucket.org") and len(parts) >= 2:
        url = "https://api.bitbucket.org/2.0/repositories/{}/{}/pullrequests/{}/comments".format(
            parts[0], parts[1], pull_request)
        return url, {"content": {"raw": body}}
    if host == "dev.azure.com" and len(parts) >= 4 and parts[2] == "_git":
        org, project, repo = parts[0], parts[1], parts[3]
        url = "https://dev.azure.com/{}/{}/_apis/git/repositories/{}/pullRequests/{}/threads?api-version=7.1".format(
            org, project, repo, pull_request)
        return url, {"comments": [{"parentCommentId": 0, "content": body, "commentType": 1}], "status": 1}
    if host.endswith(".visualstudio.com") and len(parts) >= 3 and parts[1] == "_git":
        org = host.split(".", 1)[0]
        project, repo = parts[0], parts[2]
        url = "https://dev.azure.com/{}/{}/_apis/git/repositories/{}/pullRequests/{}/threads?api-version=7.1".format(
            org, project, repo, pull_request)
        return url, {"comments": [{"parentCommentId": 0, "content": body, "commentType": 1}], "status": 1}
    raise ValueError("unsupported repository host {!r}".format(host or repo_link))


def post_comment(repo_link: str, pull_request: str, body: str, username: str, password: str) -> None:
    url, payload = comment_request(repo_link, pull_request, body)
    token = base64.b64encode("{}:{}".format(username, password).encode()).decode()
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Basic {}".format(token), "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body-file", required=True)
    args = parser.parse_args(argv)
    pull_request = os.environ.get("DRONE_PULL_REQUEST", "").strip()
    repo_link = os.environ.get("DRONE_REPO_LINK", "").strip()
    username = os.environ.get("DRONE_NETRC_USERNAME", "")
    password = os.environ.get("DRONE_NETRC_PASSWORD", "")
    if not pull_request:
        print("comment skipped: DRONE_PULL_REQUEST is empty", file=sys.stderr)
        return 0
    if not repo_link or not username or not password:
        print("comment failed: clone URL or netrc credentials are missing", file=sys.stderr)
        return 0
    try:
        with open(args.body_file, encoding="utf-8") as handle:
            body = handle.read().strip()
        if not body:
            print("comment failed: summary is empty", file=sys.stderr)
            return 0
        post_comment(repo_link, pull_request, body, username, password)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        print("comment failed: {}".format(exc), file=sys.stderr)
        return 0
    print("comment posted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
