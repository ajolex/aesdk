"""Write replication-package documentation, including the AI Use Statement.

Follows two current standards:

- **World Bank AI reproducibility guidelines** (living document, 2026): if an
  AI output appears, directly or transformed, in the knowledge product, the
  package must document the tool, the inputs, the outputs, and the human
  review (Section 3) and the README must carry an AI Use Statement. If AI only
  helped write code that was then run, the script is the auditable output and a
  one-line disclosure is enough.
- **AEA Data Editor README template**: overview, data availability,
  computational requirements, programs, instructions, and list of exhibits.

``write_replication_package`` fills in everything AESDK already knows from the
plan, the ``.aesdk.json`` audit trail, and the AI passport, and marks what only
the researcher can supply as ``TODO``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

OUTPUT_ROLES = {
    "text_classification",
    "data_extraction",
    "variable_construction",
    "summarization",
    "narrative_drafting",
    "literature_summarization",
}
_PRODUCTS = {"anthropic": "Claude", "openai": "ChatGPT / OpenAI API", "google": "Gemini", "github": "GitHub Copilot"}
_ACCESS = {
    "web_interface": "Web interface",
    "api": "API",
    "institutional_license": "Institutional license",
    "coding_agent": "Coding agent",
}
README_START = "<!-- aesdk:ai-use-statement:start -->"
README_END = "<!-- aesdk:ai-use-statement:end -->"
MISSING = "MISSING - fill in"


@dataclass
class PackageResult:
    in_scope: bool
    statement: str
    missing_fields: list[str]
    files_written: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "warn" if self.missing_fields else "pass"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "ai_output_in_product": self.in_scope,
            "ai_use_statement": self.statement,
            "missing_fields": self.missing_fields,
            "files_written": self.files_written,
        }


def _load(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {}
    target = Path(path)
    if not target.exists():
        return {}
    text = target.read_text(encoding="utf-8-sig")
    data = json.loads(text) if target.suffix.lower() == ".json" else yaml.safe_load(text)
    return data if isinstance(data, dict) else {}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def merged_ai_use(pap: dict[str, Any], proposal: dict[str, Any]) -> dict[str, Any]:
    merged = dict(pap.get("ai_use") or {})
    for key, value in (proposal.get("ai_use") or {}).items():
        if value is not None:
            merged[key] = value
    return merged


def ai_output_in_product(ai_use: dict[str, Any]) -> bool:
    """World Bank decision rule: does an AI output feed the knowledge product?"""

    if not ai_use or ai_use.get("used") is not True:
        return False
    roles = set(_as_list(ai_use.get("role")))
    return bool(ai_use.get("ai_output_used_as_data") or _as_list(ai_use.get("outputs_in_product")) or roles & OUTPUT_ROLES)


def _tool_name(ai_use: dict[str, Any]) -> str:
    if ai_use.get("agent_tool"):
        return str(ai_use["agent_tool"])
    provider = str(ai_use.get("provider") or "")
    product = _PRODUCTS.get(provider.lower().split(",")[0].strip())
    if product and ai_use.get("access_method") == "api":
        return f"{product} (API)"
    return product or provider or MISSING


def _model(ai_use: dict[str, Any]) -> str:
    model = ai_use.get("model")
    if not model:
        return MISSING
    version = ai_use.get("model_version")
    return f"{model} ({version})" if version else str(model)


def _files(value: Any, empty: str = MISSING) -> str:
    items = [str(item) for item in _as_list(value) if item]
    return ", ".join(f"`{item}`" for item in items) if items else empty


def _parameters(ai_use: dict[str, Any]) -> str:
    if ai_use.get("access_method") in {"web_interface"}:
        return "Not configurable (web interface)."
    parts = []
    for key, label in (
        ("temperature", "Temperature"),
        ("top_p", "Top-p"),
        ("max_tokens", "Max tokens"),
        ("reasoning_effort", "Reasoning effort"),
        ("thinking_budget_tokens", "Thinking budget (tokens)"),
        ("seed", "Seed"),
    ):
        if ai_use.get(key) not in (None, ""):
            parts.append(f"{label}: {ai_use[key]}")
    if not parts:
        return "Not configurable, or provider defaults (no generation settings were recorded)."
    return "; ".join(parts) + ". Settings not listed used provider defaults."


def section3_fields(ai_use: dict[str, Any]) -> list[tuple[str, list[tuple[str, str]]]]:
    """The World Bank Section 3 fields, filled from ``ai_use``."""

    dates = _as_list(ai_use.get("access_dates"))
    review_process = ai_use.get("review_process") or (
        "; ".join(str(x) for x in _as_list(ai_use.get("review_checklist"))) if ai_use.get("review_checklist") else None
    )
    return [
        (
            "3.1 Tool identification",
            [
                ("Tool name", _tool_name(ai_use)),
                ("Model version", _model(ai_use)),
                ("Provider", str(ai_use.get("provider") or MISSING)),
                ("Access method", _ACCESS.get(str(ai_use.get("access_method")), str(ai_use.get("access_method") or MISSING))),
                ("Access date(s)", ", ".join(str(d) for d in dates) if dates else MISSING),
                ("Language", str(ai_use.get("prompt_language") or "English")),
            ],
        ),
        (
            "3.2 Inputs",
            [
                ("System prompt", _files(ai_use.get("system_prompt_files"), "None")),
                ("User prompt(s)", _files(ai_use.get("prompt_files"))),
                ("Agent session transcript(s)", _files(ai_use.get("session_files"), "None archived")),
                ("Input data", _files(ai_use.get("input_files"))),
                ("Parameters", _parameters(ai_use)),
                (
                    "Processing structure",
                    str(ai_use.get("processing_structure") or (f"{ai_use['items_processed']} item(s)" if ai_use.get("items_processed") else MISSING)),
                ),
                ("Output schema", _files(ai_use.get("structured_output_schema_files"), "None")),
                ("Batch / request ids", ", ".join(str(b) for b in _as_list(ai_use.get("batch_ids"))) or "None"),
            ],
        ),
        (
            "3.3 Outputs",
            [
                ("Raw AI output", _files(ai_use.get("output_files"))),
                ("Final output", _files(ai_use.get("final_output_files"))),
                ("Used in", ", ".join(str(x) for x in _as_list(ai_use.get("outputs_in_product"))) or MISSING),
                ("AI-derived variables", ", ".join(str(x) for x in _as_list(ai_use.get("ai_derived_variables"))) or "None"),
                ("Changes", str(ai_use.get("output_changes") or MISSING)),
            ],
        ),
        (
            "3.4 Human review",
            [
                ("Review process", str(review_process or MISSING)),
                ("Validation criteria", str(ai_use.get("validation_criteria") or ai_use.get("qa_sample_plan") or MISSING)),
                ("Reviewer", str(ai_use.get("reviewer") or ai_use.get("reviewer_role") or MISSING)),
                ("Review date", str(ai_use.get("review_date") or MISSING)),
                ("Review evidence", _files(ai_use.get("review_files"), "None archived")),
            ],
        ),
    ]


def ai_use_statement(ai_use: dict[str, Any], log_path: str = "ai_documentation/ai_log.md") -> str:
    """The README AI Use Statement, worded like the World Bank example."""

    if not ai_use or ai_use.get("used") is not True:
        return "No AI tools produced outputs used in this package."
    tool, model = _tool_name(ai_use), ai_use.get("model")
    if not ai_output_in_product(ai_use):
        model_text = f" ({model})" if model else ""
        return (
            f"Code was developed with the assistance of {tool}{model_text}. The scripts in this package are the "
            "auditable output; no AI-generated result appears in the findings, tables, or exhibits."
        )
    exhibits = [str(x) for x in _as_list(ai_use.get("outputs_in_product"))]
    variables = [str(x) for x in _as_list(ai_use.get("ai_derived_variables"))]
    if exhibits:
        subject, verb = " and ".join(exhibits), "were" if len(exhibits) > 1 else "was"
    elif variables:
        subject, verb = f"The AI-derived variables ({', '.join(variables)})", "were"
    else:
        subject, verb = "The AI-generated outputs", "were"
    details = [str(ai_use.get("provider") or tool)]
    dates = [str(d) for d in _as_list(ai_use.get("access_dates"))]
    if dates:
        details.append(f"accessed {', '.join(dates)}")
    access = _ACCESS.get(str(ai_use.get("access_method")))
    via = f" via the {access if access == 'API' else access.lower()}" if access else ""
    return (
        f"{subject} {verb} generated using {model or tool} ({', '.join(details)}){via}. Full documentation, "
        f"including prompt text, raw outputs, and human review notes, is in `{log_path}`."
    )


def render_ai_log(ai_use: dict[str, Any], passport_path: str | None = None) -> tuple[str, list[str]]:
    missing: list[str] = []
    lines = [
        "# AI documentation log",
        "",
        "Documents each AI output that appears, directly or transformed, in this package's findings, tables, or "
        "exhibits, following the World Bank AI reproducibility guidelines (Section 3). Generated by AESDK from the "
        "project's `ai_use` record; edit the fields marked MISSING.",
        "",
        "Exact replication of AI steps is not expected (language models are not deterministic). The standard is "
        "transparency: a reviewer can see which model was used, exactly how it was prompted, and how the output was "
        "validated. The archived raw outputs let the analysis be reproduced without calling the model again.",
        "",
    ]
    for title, rows in section3_fields(ai_use):
        lines += [f"## {title}", "", "| Field | Record |", "|---|---|"]
        for label, value in rows:
            if value == MISSING or MISSING in value:
                missing.append(label)
            lines.append(f"| {label} | {value} |")
        lines.append("")
    lines += [
        "## Data sensitivity",
        "",
        "Confirm that no confidential, partner-restricted, or personal data was sent to a commercial AI tool, or that "
        "the tool used is approved for that data classification. De-identify or aggregate data first where feasible.",
        "",
    ]
    if passport_path:
        lines += [
            "## Verification",
            "",
            f"`{passport_path}` (AESDK AI Replicability Passport) hashes every file listed above and records whether "
            "the analysis can be replicated from archived artifacts.",
            "",
        ]
    return "\n".join(lines), missing


# --------------------------------------------------------------------------
# README
# --------------------------------------------------------------------------


def _software(blob: dict[str, Any]) -> list[str]:
    languages = {
        str((event.get("payload") or {}).get("language"))
        for event in blob.get("events", [])
        if event.get("event_type") == "execute" and (event.get("payload") or {}).get("language")
    }
    rows = []
    labels = {"python": "Python", "r": "R", "stata": "Stata"}
    for language in sorted(languages) or ["python"]:
        rows.append(f"- {labels.get(language, language)} (TODO: version)")
    return rows


def _seeds(blob: dict[str, Any]) -> list[str]:
    seeds = []
    for event in blob.get("events", []):
        artifacts = (event.get("payload") or {}).get("artifacts") or {}
        for key, value in artifacts.items():
            if key.endswith("_seed") and value:
                seeds.append(f"{key.replace('_seed', '').title()} seed `{value}`")
    return sorted(set(seeds))


def render_readme(project_dir: Path, pap: dict[str, Any], blob: dict[str, Any], statement: str) -> str:
    project = pap.get("project") or {}
    data = pap.get("data") or {}
    ident = pap.get("identification") or {}
    validations = [e for e in blob.get("events", []) if e.get("event_type") == "validate"]
    status = (validations[-1].get("payload") or {}).get("status") if validations else "not recorded"
    seeds = _seeds(blob)
    lines = [
        f"# Replication package: {project.get('title') or 'TODO: title'}",
        "",
        "## Overview",
        "",
        f"TODO: one paragraph on what the code does. The registered design is `{ident.get('strategy', 'TODO')}` "
        f"estimating the effect of `{ident.get('treatment_variable', 'TODO')}` on `{ident.get('outcome_variable', 'TODO')}`. "
        f"The AESDK methods check returned **{status}**; the full audit trail is `.aesdk.json`"
        + (" and `workflow.html`." if (project_dir / "workflow.html").exists() else "."),
        "",
        "## Data availability and provenance statements",
        "",
        f"- Source: `{data.get('source', 'TODO')}` (TODO: citation, access conditions, and licence)",
        "- TODO: statement about rights to use and redistribute the data.",
        "",
        "## Computational requirements",
        "",
        "### Software",
        "",
        *_software(blob),
        "",
        "### Controlled randomness",
        "",
        *([f"- {s} (recorded by AESDK)" for s in seeds] or ["- TODO: list random seeds and where they are set."]),
        "",
        "### Memory and runtime",
        "",
        "- TODO: approximate runtime and hardware.",
        "",
        "## Description of programs",
        "",
        "- TODO: list each script and what it produces.",
        "",
        "## Instructions to replicators",
        "",
        "- TODO: the order to run the scripts.",
        "",
        "## List of tables and figures",
        "",
        "| Exhibit | Program | Output file |",
        "|---|---|---|",
        "| TODO | | |",
        "",
        "## AI Use Statement",
        "",
        README_START,
        statement,
        README_END,
        "",
        "## References",
        "",
        "- TODO",
        "",
    ]
    return "\n".join(lines)


def _upsert_statement(readme: str, statement: str) -> str:
    block = f"{README_START}\n{statement}\n{README_END}"
    if README_START in readme and README_END in readme:
        return re.sub(re.escape(README_START) + r".*?" + re.escape(README_END), lambda _: block, readme, flags=re.DOTALL)
    return readme.rstrip() + "\n\n## AI Use Statement\n\n" + block + "\n"


def write_replication_package(
    *,
    pap_path: str | Path,
    proposal_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    blob_path: str | Path | None = None,
    write_readme: bool = True,
) -> PackageResult:
    """Write ``ai_documentation/ai_log.md`` (when in scope), the AI passport, and the README section."""

    pap_file = Path(pap_path)
    out = Path(output_dir) if output_dir else pap_file.parent
    out.mkdir(parents=True, exist_ok=True)
    pap, proposal = _load(pap_file), _load(proposal_path)
    blob = _load(blob_path or (pap_file.parent / ".aesdk.json"))
    ai_use = merged_ai_use(pap, proposal)
    in_scope = ai_output_in_product(ai_use)
    written: list[str] = []
    missing: list[str] = []
    passport_rel = None

    if ai_use.get("used") is True:
        from aesdk.agent.ai_passport import write_ai_passport

        docs = out / "ai_documentation"
        docs.mkdir(exist_ok=True)
        passport = write_ai_passport(pap_path=pap_file, proposal_path=proposal_path, output_path=docs / "ai.lock.json")
        passport_rel = "ai_documentation/ai.lock.json"
        written.append(str(passport.path))
        if in_scope:
            log_text, missing = render_ai_log(ai_use, passport_rel)
            log_path = docs / "ai_log.md"
            log_path.write_text(log_text, encoding="utf-8")
            written.append(str(log_path))

    statement = ai_use_statement(ai_use)
    if write_readme:
        readme = out / "README.md"
        if readme.exists():
            readme.write_text(_upsert_statement(readme.read_text(encoding="utf-8"), statement), encoding="utf-8")
        else:
            readme.write_text(render_readme(out, pap, blob, statement), encoding="utf-8")
        written.append(str(readme))
    return PackageResult(in_scope=in_scope, statement=statement, missing_fields=missing, files_written=written)


__all__ = [
    "PackageResult",
    "ai_output_in_product",
    "ai_use_statement",
    "render_ai_log",
    "section3_fields",
    "write_replication_package",
]

