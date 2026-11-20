"""Fail-closed deployment risk checks; no real configuration changes or test pushes."""

import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location(
    "publication_preflight",
    Path(__file__).resolve().parents[2] / "scripts/cloudflare_publication_preflight.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def project(**overrides):
    cfg = {
        "owner": "pshk-star",
        "repo_name": "giic-invest",
        "production_branch": "main",
        "preview_deployment_setting": "none",
        "production_deployments_enabled": True,
    }
    cfg.update(overrides)
    return {
        "name": "giic-invest",
        "source": {"type": "github", "config": cfg},
        "deployment_configs": {
            "production": {"env_vars": {"SECRET": "must-not-appear"}}
        },
    }


def test_safe_preview_exclusion_does_not_require_modifying_production():
    r = module.assess_project(
        project(), "pshk-star/giic-invest", "codex/publish-7ea5e97"
    )
    assert r["pages_branch_excluded"] is True
    assert r["config"]["production_deployments_enabled"] is True
    assert "must-not-appear" not in str(r)


@pytest.mark.parametrize(
    "change,branch",
    [
        ({"preview_deployment_setting": "all"}, "dev"),
        (
            {
                "preview_deployment_setting": "custom",
                "preview_branch_excludes": ["dev"],
            },
            "dev",
        ),
        ({"production_branch": None}, "dev"),
        ({"repo_name": "other"}, "dev"),
        ({}, "main"),
    ],
)
def test_unknown_custom_other_repo_or_production_cannot_be_declared_safe(
    change, branch
):
    assert (
        module.assess_project(project(**change), "pshk-star/giic-invest", branch)[
            "pages_branch_excluded"
        ]
        is False
    )


def test_missing_credential_does_not_probe_a_push_or_claim_safety():
    r = module.run(
        "04292a03625781830e24113f88c94aca", "pshk-star/giic-invest", "dev", None
    )
    assert r["status"] == "blocked"
    assert r["global_publication_clearance"] is False
    assert r["code_uploaded"] is False
