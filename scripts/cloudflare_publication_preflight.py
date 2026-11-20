#!/usr/bin/env python3
"""Read-only Cloudflare Pages assessment. Never pushes code or changes a setting.

Token: CLOUDFLARE_PAGES_READ_TOKEN in the secure environment; Account/Cloudflare
Pages/Read only. Output excludes env_vars, build secrets, deployment configuration
and authentication material. A Pages-only pass is not global publication clearance.
"""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request


def assess_project(project, repository, branch):
    source = project.get("source") or {}
    cfg = source.get("config") or {}
    safe_config = {
        k: cfg.get(k)
        for k in (
            "owner",
            "repo_name",
            "production_branch",
            "production_deployments_enabled",
            "preview_deployment_setting",
            "preview_branch_includes",
            "preview_branch_excludes",
        )
    }
    result = {
        "name": project.get("name"),
        "source_type": source.get("type"),
        "config": safe_config,
        "pages_branch_excluded": False,
    }
    owner_repo = f"{cfg.get('owner','')}/{cfg.get('repo_name','')}".lower()
    if source.get("type") != "github" or owner_repo != repository.lower():
        result["reason"] = (
            "Repository link is absent or differs; no inference of safety."
        )
    elif not cfg.get("production_branch"):
        result["reason"] = "Production branch is unknown."
    elif branch == cfg["production_branch"]:
        result["reason"] = "Target is the production branch; publication forbidden."
    elif cfg.get("preview_deployment_setting") == "none":
        result.update(
            pages_branch_excluded=True,
            reason="Automatic preview deployments are disabled; target is not production.",
        )
    else:
        result["reason"] = (
            "Preview deployment may execute or custom rules need manual review. No test push."
        )
    return result


def run(account, repository, branch, token):
    report = {
        "account_id": account,
        "repository": repository,
        "target_branch": branch,
        "read_only": True,
        "code_uploaded": False,
        "global_publication_clearance": False,
        "projects": [],
    }
    if not token:
        return {
            **report,
            "status": "blocked",
            "reason": "Missing CLOUDFLARE_PAGES_READ_TOKEN; current Pages branch controls cannot be read.",
        }
    if not re.fullmatch(r"[a-fA-F0-9]{32}", account):
        raise ValueError("Account ID must be 32 hexadecimal characters")
    matching = []
    try:
        # Inspect every project linked to this repository in the known account, not just one name.
        for page in range(1, 21):
            request = urllib.request.Request(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/pages/projects?page={page}&per_page=100",
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept": "application/json",
                },
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
            if payload.get("success") is not True:
                return {
                    **report,
                    "status": "blocked",
                    "reason": "Cloudflare did not confirm a successful read.",
                }
            projects = payload.get("result")
            if not isinstance(projects, list):
                return {
                    **report,
                    "status": "blocked",
                    "reason": "Unexpected Cloudflare response shape.",
                }
            for project in projects:
                c = (project.get("source") or {}).get("config") or {}
                if (
                    f"{c.get('owner','')}/{c.get('repo_name','')}".lower()
                    == repository.lower()
                ):
                    matching.append(assess_project(project, repository, branch))
            info = payload.get("result_info") or {}
            if (
                len(projects) < 100
                or info.get("total_pages") is not None
                and page >= info["total_pages"]
            ):
                break
        else:
            return {
                **report,
                "status": "blocked",
                "reason": "Project enumeration incomplete; no publication clearance.",
            }
    except urllib.error.HTTPError as exc:
        return {
            **report,
            "status": "blocked",
            "http_status": exc.code,
            "reason": "Cloudflare rejected read access; no credential or response body recorded.",
        }
    except (urllib.error.URLError, TimeoutError, ValueError):
        return {
            **report,
            "status": "blocked",
            "reason": "Cloudflare read failed; no publication clearance.",
        }
    report["projects"] = matching
    if not matching:
        return {
            **report,
            "status": "blocked",
            "reason": "No matching GitHub-linked Pages project was established.",
        }
    eligible = all(p["pages_branch_excluded"] for p in matching)
    return {
        **report,
        "status": "pages_only_verified" if eligible else "blocked",
        "reason": (
            "Known-account Pages rules exclude this branch; other accounts/integrations and GitHub workflows/hooks still require review."
            if eligible
            else "At least one linked Pages project may deploy."
        ),
        "known_account_pages_excludes_branch": eligible,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="04292a03625781830e24113f88c94aca")
    parser.add_argument("--repository", default="pshk-star/giic-invest")
    parser.add_argument("--branch", default="codex/publish-7ea5e97")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = run(
        args.account,
        args.repository,
        args.branch,
        os.environ.get("CLOUDFLARE_PAGES_READ_TOKEN"),
    )
    Path(args.output).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "pages_only_verified" else 2)
