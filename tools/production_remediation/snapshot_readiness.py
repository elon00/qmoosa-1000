"""Read-only GitHub CI/review snapshot. Never merges or certifies a release."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path


def query_batch(items: list[dict], token: str) -> dict:
    parts = []
    for i, item in enumerate(items):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", item["repo"]) or not isinstance(item["pr"], int) or item["pr"] < 1:
            raise ValueError("Invalid owned repository manifest")
        parts.append(
            f'r{i}: repository(owner:"elon00", name:{json.dumps(item["repo"])})'
            f'{{pullRequest(number:{item["pr"]})'
            '{url state merged isDraft headRefOid mergeStateStatus reviewDecision '
            'commits(last:1){nodes{commit{oid statusCheckRollup{state}}}} '
            'reviewThreads(first:100){nodes{isResolved} pageInfo{hasNextPage}}}}'
        )
    data = json.dumps({"query": "query{" + " ".join(parts) + "}"}).encode()
    request = urllib.request.Request(
        "https://api.github.com/graphql", data=data, method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "QMOOSA-ReadOnly-Readiness-Snapshot"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.load(response)


def row_for(item: dict, repository: dict | None) -> dict:
    row = {**item, "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
           "production_ready": False, "code_review_state": "UNKNOWN_READER_ACCESS"}
    pr = (repository or {}).get("pullRequest")
    if not pr:
        return row
    threads = pr["reviewThreads"]
    commits = pr["commits"]["nodes"]
    commit = commits[-1]["commit"] if commits else {}
    rollup = commit.get("statusCheckRollup") or {}
    row.update({
        "url": pr["url"], "pr_state": pr["state"], "merged": pr["merged"],
        "draft": pr["isDraft"], "actual_head": pr["headRefOid"],
        "merge_state": pr["mergeStateStatus"], "review_decision": pr["reviewDecision"],
        "check_rollup": rollup.get("state", "UNKNOWN"),
        "unresolved_threads_in_page": sum(not t["isResolved"] for t in threads["nodes"]),
        "more_review_pages": threads["pageInfo"]["hasNextPage"],
    })
    if row["actual_head"] != item["expected_head"]:
        state = "HOLD_HEAD_CHANGED"
    elif pr["merged"]:
        state = "MERGED_RELEASE_NOT_CERTIFIED"
    elif pr["state"] != "OPEN":
        state = "HOLD_CLOSED_UNMERGED"
    elif pr["isDraft"] or threads["pageInfo"]["hasNextPage"] or row["unresolved_threads_in_page"]:
        state = "HOLD_REVIEW"
    elif pr["reviewDecision"] in {"CHANGES_REQUESTED", "REVIEW_REQUIRED"}:
        state = "HOLD_REQUIRED_REVIEW"
    elif commit.get("oid") != pr["headRefOid"]:
        state = "HOLD_COMMIT_OBSERVATION"
    elif rollup.get("state") != "SUCCESS" or pr["mergeStateStatus"] != "CLEAN":
        state = "HOLD_CHECKS_OR_PROTECTION"
    else:
        state = "CANDIDATE_FOR_CODE_REVIEW_ONLY"
    row["code_review_state"] = state
    return row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if manifest["owner"] != "elon00":
        raise ValueError("This reader is restricted to elon00 repositories")
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("A read-only GitHub token is required")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    rows, errors = [], []
    items = manifest["repositories"]
    for start in range(0, len(items), 20):
        batch = items[start:start + 20]
        try:
            result = query_batch(batch, token)
            data = result.get("data") or {}
            if result.get("errors"):
                errors.append({"offset": start, "reason": "GraphQL access/schema errors; missing rows remain unknown"})
            rows.extend(row_for(item, data.get(f"r{i}")) for i, item in enumerate(batch))
        except (OSError, urllib.error.URLError, ValueError, KeyError) as exc:
            errors.append({"offset": start, "reason": type(exc).__name__})
            rows.extend(row_for(item, None) for item in batch)
        report = {"scope": "CI/review metadata only", "production_ready": False,
                  "rows": rows, "errors": errors, "expected_count": len(items)}
        temporary = output / "snapshot.json.tmp"
        temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output / "snapshot.json")
        print(f"Observed {len(rows)}/{len(items)} owned PRs; reader errors: {len(errors)}")
    fields = ["repo", "pr", "scope", "expected_head", "actual_head", "pr_state",
              "check_rollup", "merge_state", "review_decision",
              "unresolved_threads_in_page", "more_review_pages", "code_review_state",
              "production_ready", "url"]
    with (output / "snapshot.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    if errors or any(r["code_review_state"] == "UNKNOWN_READER_ACCESS" for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
