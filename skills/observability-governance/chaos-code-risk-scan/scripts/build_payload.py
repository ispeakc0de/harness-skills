#!/usr/bin/env python3
"""Build the MCP payloads for a code or CI risk scan.

  scan      body for harness_create(resource_type=chaos_risk_scan)
  findings  body for harness_execute(resource_type=chaos_risk_scan, action=submit_findings)

The default scan type is CodeRepository. Pass --scan-type CIRiskScan only for a
pull-request clone. Findings stay untagged unless --range is set.

Usage:
  build_payload.py scan --inventory INVENTORY.json [--link MODULE=SERVICE ...] [--out FILE]
  build_payload.py findings --findings VALID.json [--out FILE]
"""

import argparse
import re
import sys
import time
from typing import List, Optional

from _common import MAX_FINDINGS, load_json, normalize_module, unwrap_list, write_json

FINDING_FIELDS = (
    "riskRuleId", "riskName", "description", "impact", "module",
    "evidence", "remediation", "resilienceTestingRec", "codeLocations", "callSiteCount",
)
PROVIDERS = {"github.com": "github", "gitlab.com": "gitlab", "bitbucket.org": "bitbucket"}


def slug(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", s.lower())).strip("-")


def provider_for(repo_url: str) -> str:
    host = repo_url.split("/", 1)[0]
    if host in PROVIDERS:
        return PROVIDERS[host]
    if "harness" in host:
        return "harness"
    return "git"


def parse_links(links: List[str]) -> List[dict]:
    out, seen = [], set()
    for link in links:
        module, sep, service = link.partition("=")
        module, service = normalize_module(module), service.strip()
        if not sep or not service:
            raise SystemExit("error: --link must be MODULE=SERVICE_IDENTITY, got {!r}".format(link))
        if module in seen:
            raise SystemExit("error: module {} is linked more than once".format(module))
        seen.add(module)
        out.append({"module": module, "chaosServiceIdentity": service})
    return out


def build_scan(inventory: dict, links: List[str], scan_type: str = "CodeRepository",
               scope: Optional[str] = None, pull_request: Optional[str] = None,
               target_branch: Optional[str] = None, base_sha: Optional[str] = None) -> dict:
    if scan_type not in ("CodeRepository", "CIRiskScan"):
        raise SystemExit("error: --scan-type must be CodeRepository or CIRiskScan")
    repo = inventory["repo"]
    repo_url, commit = repo.get("repoURL"), repo.get("commitSHA")
    if not repo_url:
        raise SystemExit("error: the repository has no origin remote; set one so risks can be keyed to it")
    repo_name = repo_url.rsplit("/", 1)[-1]
    short = (commit or "")[:8]
    stamp = time.strftime("%Y%m%d%H%M")

    modules = {m["path"] for m in inventory.get("modules", [])}
    linked = parse_links(links)
    unknown = [item["module"] for item in linked if item["module"] not in modules]
    if unknown:
        print("warning: linked modules not detected by inventory: {}".format(", ".join(unknown)), file=sys.stderr)

    source = {"repoURL": repo_url, "commitSHA": commit, "provider": provider_for(repo_url)}
    if repo.get("branch"):
        source["branch"] = repo["branch"]
    if linked:
        source["linkedServices"] = linked

    if scan_type == "CodeRepository":
        identity = "code-scan-{}-{}-{}".format(slug(repo_name)[:30], short, stamp)
        name, tags = "Code scan {}@{}".format(repo_name, short), ["code-scan"]
    else:
        scope = scope or "pullRequest"
        if scope == "pullRequest" and not (pull_request and target_branch and base_sha):
            raise SystemExit("error: a pull request scan needs --pull-request, --target-branch and --base-sha")
        identity = "ci-scan-{}-{}-{}".format(slug(repo_name)[:30], short, stamp)
        name, tags = "CI risk scan {}@{}".format(repo_name, short), ["ci-scan"]
        source["scope"] = scope
        if pull_request:
            source["pullRequestNumber"] = str(pull_request)
        if target_branch:
            source["targetBranch"] = target_branch
        if base_sha:
            source["baseSHA"] = base_sha
    return {
        "identity": identity,
        "name": name,
        "tags": tags,
        "scanType": scan_type,
        "detectionMethod": "External",
        "source": {"codeRepository": source},
    }


def build_findings(validated, ci_range: Optional[str] = None) -> dict:
    findings = []
    for f in unwrap_list(validated, "valid", "findings"):
        out = {k: f[k] for k in FINDING_FIELDS if f.get(k) not in (None, "", [])}
        if ci_range:
            out["tags"] = ["ciRange:{}".format(ci_range)]
        out["codeLocations"] = [
            {"file": l["file"], "startLine": l["startLine"], "endLine": l["endLine"], "snippet": l["snippet"]}
            for l in f["codeLocations"]
        ]
        findings.append(out)
    if len(findings) > MAX_FINDINGS:
        raise SystemExit("error: {} findings; at most {} per scan. Re-run validate_evidence.py with a lower "
                         "--max-per-module.".format(len(findings), MAX_FINDINGS))
    return {"findings": findings}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("scan")
    scan.add_argument("--inventory", required=True)
    scan.add_argument("--link", action="append", default=[], help="MODULE=CHAOS_SERVICE_IDENTITY (repeatable)")
    scan.add_argument("--scan-type", default="CodeRepository", choices=("CodeRepository", "CIRiskScan"))
    scan.add_argument("--scope", choices=("branch", "commit", "pullRequest"))
    scan.add_argument("--pull-request")
    scan.add_argument("--target-branch")
    scan.add_argument("--base-sha")
    scan.add_argument("--out", default="-")
    fnd = sub.add_parser("findings")
    fnd.add_argument("--findings", required=True, help="validate_evidence.py output")
    fnd.add_argument("--range", dest="ci_range", choices=("commit", "pullRequest"),
                     help="tag findings with ciRange:<range>; omit for a code scan")
    fnd.add_argument("--out", default="-")
    args = parser.parse_args(argv)

    if args.cmd == "scan":
        write_json(args.out, build_scan(
            load_json(args.inventory), args.link, args.scan_type, args.scope,
            args.pull_request, args.target_branch, args.base_sha,
        ))
    else:
        write_json(args.out, build_findings(load_json(args.findings), args.ci_range))
    return 0


if __name__ == "__main__":
    sys.exit(main())
