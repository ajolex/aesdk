"""Agent-friendly gated analysis execution."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aesdk.agent.ai_passport import build_ai_passport
from aesdk.agent.conformance import ConformanceResult, check_code_conformance, verify_outputs
from aesdk.agent.preflight import PreflightResult, preflight
from aesdk.config import config
from aesdk.core.project import Project
from aesdk.sandbox.runner import SandboxResult, SandboxRunner, infer_language_from_path, normalize_language


@dataclass(frozen=True)
class AnalysisRunResult:
    preflight: PreflightResult
    sandbox: SandboxResult | None
    blob_path: str | None
    warning_acknowledgement_required: bool = False
    ai_lock: dict[str, Any] | None = None
    code_check: ConformanceResult | None = None
    output_check: dict[str, Any] | None = None
    code_check_overridden: bool = False

    @property
    def blocked(self) -> bool:
        sandbox_blocked = bool(self.sandbox and self.sandbox.status == "block")
        ai_lock_blocked = bool(self.ai_lock and self.ai_lock.get("status") == "block")
        code_blocked = bool(self.code_check and self.code_check.blocked and not self.code_check_overridden)
        return (
            self.preflight.blocked
            or self.warning_acknowledgement_required
            or sandbox_blocked
            or ai_lock_blocked
            or code_blocked
        )

    @property
    def status(self) -> str:
        if self.warning_acknowledgement_required:
            return "warn"
        if self.blocked:
            return "block"
        if self.output_check and self.output_check.get("status") in {"fail", "warn"}:
            return "warn"
        return self.sandbox.status if self.sandbox else self.preflight.status


def run_analysis(
    *,
    method: str,
    pap_path: str | Path,
    proposal: dict[str, Any] | str | Path,
    code: str | None = None,
    code_path: str | Path | None = None,
    language: str | None = None,
    blob_path: str | Path | None = None,
    context: str = "production",
    conformance: str = "strict",
    policy_version: str = "1.0.0",
    acknowledge_warnings: bool = False,
    timeout_seconds: int | None = None,
    code_check_override: str | None = None,
) -> AnalysisRunResult:
    """Run preflight, check the code against the plan, execute, then verify the output.

    Execution happens only if governance passes and the code implements the
    registered plan (outcome, treatment, fixed effects, standard errors). A
    code-check block can be overridden only with a written justification
    (``code_check_override``), which is recorded in ``.aesdk.json``.
    """

    gate = preflight(method=method, pap_path=pap_path, proposal=proposal, conformance=conformance)
    if gate.blocked:
        return AnalysisRunResult(preflight=gate, sandbox=None, blob_path=str(blob_path) if blob_path else None)
    if gate.status == "warn" and not acknowledge_warnings:
        return AnalysisRunResult(
            preflight=gate,
            sandbox=None,
            blob_path=str(blob_path) if blob_path else None,
            warning_acknowledgement_required=True,
        )
    active_code = code
    if active_code is None and code_path is not None:
        active_code = Path(code_path).read_text(encoding="utf-8-sig")
    if active_code is None:
        return AnalysisRunResult(preflight=gate, sandbox=None, blob_path=str(blob_path) if blob_path else None)
    active_language = normalize_language(language) if language else infer_language_from_path(code_path)

    project = Project.create(
        pap_path=pap_path,
        proposal_path=proposal if isinstance(proposal, (str, Path)) else None,
        blob_path=blob_path,
        context=context,
        conformance=conformance,
        policy_version=policy_version,
        sandbox_runner=SandboxRunner(
            mem_limit_mb=config.sandbox_mem_limit_mb,
            cpu_limit_sec=timeout_seconds or config.sandbox_cpu_limit_sec,
            artifact_dir=(Path(blob_path).parent if blob_path else Path(pap_path).parent),
        ),
    )
    project.propose_model(gate.proposal or {})
    validation = project.validate()
    if validation.blocked:
        return AnalysisRunResult(
            preflight=PreflightResult(
                method_id=gate.method_id,
                context=gate.context,
                validation=validation,
                pap_path=str(pap_path),
                proposal=gate.proposal,
            ),
            sandbox=None,
            blob_path=str(project.blob_path),
        )
    code_check = check_code_conformance(active_code, active_language, project.pap, gate.proposal or {})
    project.record_check("code_conformance", code_check.to_dict())
    overridden = False
    if code_check.blocked:
        if code_check_override and code_check_override.strip():
            project.record_check(
                "code_check_override",
                {
                    "rule_ids": [f.code for f in code_check.findings if f.severity == "error"],
                    "justification": code_check_override.strip(),
                },
            )
            overridden = True
        else:
            return AnalysisRunResult(
                preflight=gate, sandbox=None, blob_path=str(project.blob_path), code_check=code_check
            )
    elif code_check.status == "warn" and not acknowledge_warnings:
        return AnalysisRunResult(
            preflight=gate,
            sandbox=None,
            blob_path=str(project.blob_path),
            warning_acknowledgement_required=True,
            code_check=code_check,
        )
    if _has_ai_use_metadata(project.pap, gate.proposal or {}):
        ai_lock = build_ai_passport(
            pap=project.pap,
            pap_path=pap_path,
            proposal=gate.proposal or {},
            proposal_path=proposal if isinstance(proposal, (str, Path)) else None,
        )
        _attach_execution_code_check(ai_lock, code=active_code, code_path=code_path)
        project.record_ai_lock(ai_lock)
        if ai_lock.get("status") == "block":
            return AnalysisRunResult(
                preflight=gate, sandbox=None, blob_path=str(project.blob_path), ai_lock=ai_lock, code_check=code_check
            )
        if ai_lock.get("status") == "warn" and not acknowledge_warnings:
            return AnalysisRunResult(
                preflight=gate,
                sandbox=None,
                blob_path=str(project.blob_path),
                warning_acknowledgement_required=True,
                ai_lock=ai_lock,
                code_check=code_check,
            )
    sandbox = project.execute(active_code, language=active_language, timeout_seconds=timeout_seconds)
    output_check = None
    if sandbox.status != "block":
        output_check = verify_outputs(_run_output_text(sandbox), project.pap, gate.proposal or {})
        project.record_check("output_verification", output_check)
    return AnalysisRunResult(
        preflight=gate,
        sandbox=sandbox,
        blob_path=str(project.blob_path),
        ai_lock=ai_lock if _has_ai_use_metadata(project.pap, gate.proposal or {}) else None,
        code_check=code_check,
        output_check=output_check,
        code_check_overridden=overridden,
    )


def _run_output_text(sandbox: SandboxResult) -> str:
    parts = [sandbox.stdout or "", sandbox.stderr or ""]
    log_path = (sandbox.artifacts or {}).get("stata_log_path")
    if log_path:
        try:
            parts.append(Path(log_path).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n".join(parts)


def _has_ai_use_metadata(pap: dict[str, Any], proposal: dict[str, Any]) -> bool:
    return isinstance(pap.get("ai_use"), dict) or isinstance(proposal.get("ai_use"), dict)


def _attach_execution_code_check(
    ai_lock: dict[str, Any],
    *,
    code: str,
    code_path: str | Path | None,
) -> None:
    ai_use = ai_lock.get("ai_use", {})
    roles = ai_use.get("role", [])
    if isinstance(roles, str):
        roles = [roles]
    if "code_generation" not in roles:
        return
    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    records = ai_lock.get("artifact_hashes", {}).get("code_files", [])
    archived_hashes = {str(record.get("sha256")) for record in records if record.get("sha256")}
    archived_paths = {Path(str(record.get("resolved_path"))).resolve() for record in records if record.get("resolved_path")}
    path_matches = False
    if code_path is not None:
        try:
            path_matches = Path(code_path).resolve() in archived_paths
        except OSError:
            path_matches = False
    if code_hash in archived_hashes or path_matches:
        ai_lock["executed_code"] = {
            "code_sha256": code_hash,
            "code_path": str(code_path) if code_path else None,
            "matches_archived_code": True,
        }
        return
    ai_lock["executed_code"] = {
        "code_sha256": code_hash,
        "code_path": str(code_path) if code_path else None,
        "matches_archived_code": False,
    }
    ai_lock.setdefault("findings", []).append(
        {
            "severity": "error",
            "code": "EXECUTED_CODE_NOT_ARCHIVED",
            "message": "The executed code does not match any hashed ai_use.code_files artifact.",
        }
    )
    ai_lock["status"] = "block"
