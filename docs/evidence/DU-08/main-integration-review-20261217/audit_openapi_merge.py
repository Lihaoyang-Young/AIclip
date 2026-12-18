"""Independent parent-to-target OpenAPI semantic preservation audit."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs/evidence/DU-08/main-integration-review-20261217/raw/openapi-parent-audit-01.json"
ORIGINAL = "a047fbd0818cd525036271c9cc0486cef5c65605"
MAIN = "f0ca94b0d69ba76356710c8bd029d3c9282843d6"
TARGET = "2af8a0a63c6e355aaaac59ffdb9442ab40ff432c"


def at(commit: str) -> dict:
    raw = subprocess.run(
        ["git", "show", f"{commit}:contracts/openapi.json"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    return json.loads(raw)


def main() -> None:
    original, main_parent, target = at(ORIGINAL), at(MAIN), at(TARGET)
    target_file = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))
    assert target == target_file
    assert len(original["paths"]) == 31 and len(main_parent["paths"]) == len(target["paths"]) == 33
    added_vs_original = set(target["paths"]) - set(original["paths"])
    removed_vs_original = set(original["paths"]) - set(target["paths"])
    assert added_vs_original == {
        "/api/projects/{project_id}/plans", "/api/projects/{project_id}/plan-commands",
    }
    assert not removed_vs_original
    changed_original_route_definitions = [
        path for path in original["paths"] if original["paths"][path] != target["paths"][path]
    ]
    assert changed_original_route_definitions == []
    # No operation/security/header/permission route definition changed relative to HC07 main.
    assert main_parent["paths"] == target["paths"]
    assert main_parent["components"].get("securitySchemes") == target["components"].get("securitySchemes")
    main_schemas = main_parent["components"]["schemas"]
    target_schemas = target["components"]["schemas"]
    changed_schemas = sorted(
        name for name in set(main_schemas) | set(target_schemas)
        if main_schemas.get(name) != target_schemas.get(name)
    )
    expected_du08_schema_changes = {
        "AddClipCommand", "AddVideoTrackCommand", "AuthorizationCreateRequest",
        "AuthorizationGrantRequest", "AuthorizationRecord", "Effect", "RegistryResponse",
        "RemoveEffectCommand", "SetKeyframesCommand", "SetPlaybackRateCommand",
        "SetTrackLayerCommand", "SetTransitionCommand", "TimelineCommandRequest", "Transition",
    }
    assert set(changed_schemas) == expected_du08_schema_changes, changed_schemas
    critical_unchanged = [
        name for name in (
            "AuthorizationResponse", "AuthorizationListResponse", "NormalizationAuthorizationCreateRequest",
            "NormalizationAuthorizationResponse", "NormalizationScopePreviewRequest",
            "NormalizationScopePreviewResponse", "TimelineExportRequest", "TimelinePreviewRequest",
            "JobRetryRequest", "ProjectResponse", "TimelineEnvelope", "TimelineCommandResponse",
        ) if name in main_schemas or name in target_schemas
    ]
    for name in critical_unchanged:
        assert main_schemas.get(name) == target_schemas.get(name), name
    report = {
        "result": "PASS", "original_paths": len(original["paths"]),
        "main_paths": len(main_parent["paths"]), "target_paths": len(target["paths"]),
        "added_vs_original_du08": sorted(added_vs_original),
        "removed_vs_original_du08": sorted(removed_vs_original),
        "changed_original_route_definitions": changed_original_route_definitions,
        "main_target_route_definitions_identical": True,
        "security_schemes_identical_to_main": True,
        "changed_component_schemas_vs_main": changed_schemas,
        "critical_authorization_purpose_retry_revision_schemas_unchanged": critical_unchanged,
        "target_matches_fixed_committed_contract": True,
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
