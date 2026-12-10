#!/usr/bin/env python3
"""Write the CI scan summary for the pipeline comment step.

The agent container never receives a GitHub token. This script writes
/harness/pr-comment.md. The following Run step posts that file.

Usage:
  pr_comment.py --repo REPO --pr N --scan scan.json --findings findings.json --rules rules.json --coverage coverage.json --score 42
"""

import argparse
import json
import sys

_SEVERITY_ORDER = ("Critical", "High", "Medium", "Low")
_TOP_SEVERITIES = {"Critical", "High"}
_COMMENT_MARKER = "<!-- harness-ci-risk-scan -->"
_DEFAULT_OUT = "/harness/pr-comment.md"


def _rule_severity(rules: dict) -> dict:
    found = {}
    rows = []
    if isinstance(rules, dict):
        rows = rules.get("data") or rules.get("rules") or rules.get("content") or []
    elif isinstance(rules, list):
        rows = rules
    for rule in rows:
        if not isinstance(rule, dict):
            continue
        identity = rule.get("identity") or rule.get("riskRuleId") or ""
        severity = rule.get("severity") or (rule.get("spec") or {}).get("severity") or ""
        if identity and severity:
            found[identity] = str(severity)
    return found


def _severity(finding: dict, by_rule: dict) -> str:
    raw = finding.get("severity") or by_rule.get(finding.get("riskRuleId") or "") or ""
    titled = raw.strip().title()
    if titled in _SEVERITY_ORDER:
        return titled
    return ""


def _first_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    if not text:
        return ""
    end = text.find(". ")
    if end == -1:
        return text if text.endswith(".") else text + "."
    return text[: end + 1]


def _lines(finding: dict) -> str:
    seen = []
    for loc in finding.get("codeLocations") or []:
        start = loc.get("startLine")
        if start and start not in seen:
            seen.append(start)
    if not seen:
        return ""
    return " (lines {})".format(", ".join(str(line) for line in seen))


def _files(rows: list) -> str:
    seen = []
    for finding in rows:
        for loc in finding.get("codeLocations") or []:
            path = loc.get("file") or ""
            if path and path not in seen:
                seen.append(path)
    if not seen:
        return ""
    if len(seen) == 1:
        return seen[0]
    if len(seen) == 2:
        return "{} and {}".format(seen[0], seen[1])
    return "{}, and {}".format(", ".join(seen[:-1]), seen[-1])


def _risk_line(severity: str, finding: dict) -> str:
    name = finding.get("riskName") or finding.get("riskRuleId") or "Risk"
    if not name.endswith("."):
        name += "."
    sentence = _first_sentence(finding.get("description") or "")
    prefix = "{} {}".format(severity, name) if severity else name
    lines = _lines(finding)
    if lines and sentence.endswith("."):
        sentence = sentence[:-1]
    line = "{} {}".format(prefix, sentence) if sentence else prefix
    if lines:
        return line + lines + "."
    if line.endswith("."):
        return line
    return line + "."


def comment_body(scan: dict, findings: dict, rules=None, coverage=None, score=None) -> str:
    source = (scan.get("source") or {}).get("codeRepository") or {}
    rows = findings.get("findings") or []
    by_rule = _rule_severity(rules or {})
    grouped = {level: [] for level in _SEVERITY_ORDER}
    other = []
    for finding in rows:
        level = _severity(finding, by_rule)
        if level:
            grouped[level].append(finding)
        else:
            other.append(finding)
    counts = {level: len(grouped[level]) for level in _SEVERITY_ORDER if grouped[level]}
    count_text = ", ".join("{} {}".format(counts[level], level.lower()) for level in _SEVERITY_ORDER if level in counts)
    noun = "resilience risk" if len(rows) == 1 else "resilience risks"
    summary = "Found {} {} in this pull request".format(len(rows), noun)
    if count_text:
        summary += " ({})".format(count_text)
    files = _files(rows)
    actionable = None
    if isinstance(coverage, dict):
        actionable = (coverage.get("summary") or {}).get("actionable")
    if actionable is not None and files:
        summary += ", covering all {} actionable facts in {}".format(actionable, files)
    elif files:
        summary += " in {}".format(files)
    summary += "."
    if score in (None, ""):
        score_line = "RR Score: not available."
    else:
        score_line = "RR Score: {}.".format(score)
    lines = ["Harness CI Risk Scan", "", summary, "", score_line, ""]
    top = []
    rest = []
    for level in _SEVERITY_ORDER:
        bucket = top if level in _TOP_SEVERITIES else rest
        for finding in grouped[level]:
            bucket.append(_risk_line(level, finding))
    for finding in other:
        rest.append(_risk_line("", finding))
    if top:
        lines.extend(["Top risks", *top, ""])
    if rest:
        lines.extend(["Other risks", *rest, ""])
    identity = scan.get("identity") or ""
    if identity:
        lines.append("Scan identity: {}".format(identity))
    else:
        lines.append("Scan identity (not created):")
    commit = (source.get("commitSHA") or "")[:12]
    lines.extend(["", "Commit: {}".format(commit)])
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--scan", required=True)
    parser.add_argument("--findings", required=True)
    parser.add_argument("--rules", default="", help="Rule catalog JSON. Supplies severity for each riskRuleId.")
    parser.add_argument("--coverage", default="", help="coverage.py JSON. Supplies the actionable fact count.")
    parser.add_argument("--score", default="", help="riskSummary.score from the stored scan. Empty prints not available.")
    parser.add_argument("--out", default=_DEFAULT_OUT, help="Comment file the pipeline Run step posts.")
    args = parser.parse_args(argv)

    pr = args.pr.strip()
    if not pr.isdigit() or int(pr) <= 0:
        print("comment skipped: not a pull request scan")
        return 0
    with open(args.scan, encoding="utf-8") as handle:
        scan = json.load(handle)
    with open(args.findings, encoding="utf-8") as handle:
        findings = json.load(handle)
    rules = {}
    if args.rules:
        with open(args.rules, encoding="utf-8") as handle:
            rules = json.load(handle)
    coverage = {}
    if args.coverage:
        with open(args.coverage, encoding="utf-8") as handle:
            coverage = json.load(handle)
    body = comment_body(scan, findings, rules, coverage, args.score)
    if _COMMENT_MARKER not in body:
        body = _COMMENT_MARKER + "\n" + body
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(body)
        if not body.endswith("\n"):
            handle.write("\n")
    print("comment written to {}".format(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
