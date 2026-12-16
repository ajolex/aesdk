"""Tests for replication-package documentation (World Bank AI guidelines + AEA README)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import yaml
from typer.testing import CliRunner

import aesdk as ae
from aesdk.agent.package import README_END, README_START, ai_output_in_product, section3_fields
from aesdk.cli.main import app
from aesdk.llm import AnthropicAdapter, ResearchLLM

runner = CliRunner()
SCHEMA = {"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"], "additionalProperties": False}


class _Message(SimpleNamespace):
    def to_dict(self) -> dict:
        return {"id": self.id, "model": self.model}


class _Client:
    def __init__(self) -> None:
        reply = _Message(
            id="m", _request_id="req_1", model="claude-opus-5-5", stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text='{"label": "eligible"}')],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: reply))
        self.messages = SimpleNamespace(create=lambda **_: reply)


def test_decision_rule() -> None:
    assert not ai_output_in_product({})
    assert not ai_output_in_product({"used": True, "role": "code_generation"})
    assert ai_output_in_product({"used": True, "role": ["code_generation", "text_classification"]})
    assert ai_output_in_product({"used": True, "role": "editing", "outputs_in_product": ["Annex B summaries"]})


def test_code_assistance_only_gets_short_statement(valid_pap_dict, tmp_path: Path) -> None:
    (tmp_path / "analysis.do").write_text("reg y x\n", encoding="utf-8")
    pap = {**valid_pap_dict, "ai_use": {"used": True, "role": "code_generation", "agent_tool": "Claude Code",
                                        "model": "claude-opus-5-5", "model_metadata_source": "transcript",
                                        "languages": ["stata"], "code_files": ["analysis.do"]}}
    (tmp_path / "pap.yaml").write_text(yaml.safe_dump(pap), encoding="utf-8")
    result = ae.write_replication_package(pap_path=tmp_path / "pap.yaml")
    assert not result.in_scope and result.missing_fields == []
    assert result.statement.startswith("Code was developed with the assistance of Claude Code")
    assert not (tmp_path / "ai_documentation" / "ai_log.md").exists()
    readme = (tmp_path / "README.md").read_text()
    assert "## Computational requirements" in readme and README_START in readme


def test_research_llm_output_documents_every_section3_field(valid_pap_dict, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    llm = ResearchLLM(AnthropicAdapter(client=_Client()), archive_dir="ai_archive")
    llm.generate("Classify comment 1", system="You code survey comments.", schema=SCHEMA, record_id="c1", max_tokens=256)
    (tmp_path / "comments.csv").write_text("id,text\nc1,hello\n", encoding="utf-8")
    (tmp_path / "labels_final.csv").write_text("id,label\nc1,eligible\n", encoding="utf-8")
    (tmp_path / "review.md").write_text("Spot-checked 20% against source text.\n", encoding="utf-8")
    ai_use = llm.ai_use(
        role="text_classification",
        ai_derived_variables=["label"],
        input_files=["comments.csv"],
        outputs_in_product=["The eligibility classification in Table 3"],
        final_output_files=["labels_final.csv"],
        output_changes="None.",
        review_process="Two RAs independently coded a random sample and resolved disagreements.",
        validation_criteria="Spot-checked 20% against source documents; agreement 94%.",
        reviewer="Research associate",
        review_date="2026-12-01",
        qa_sample_plan="20% random sample",
        sensitivity_plan="Drop AI-coded rows",
    )
    assert ai_use["access_method"] == "api" and ai_use["max_tokens"] == 256
    assert ai_use["system_prompt_files"] and Path(ai_use["system_prompt_files"][0]).read_text() == "You code survey comments."
    assert ai_use["items_processed"] == 1 and "one per request" in ai_use["processing_structure"]

    pap_path = tmp_path / "pap.yaml"
    pap_path.write_text(yaml.safe_dump({**valid_pap_dict, "ai_use": ai_use}), encoding="utf-8")
    result = ae.write_replication_package(pap_path=pap_path)
    assert result.in_scope and result.missing_fields == [], result.missing_fields
    assert result.statement.startswith("The eligibility classification in Table 3 was generated using claude-opus-5-5 (Anthropic, accessed ")
    log = (tmp_path / "ai_documentation" / "ai_log.md").read_text()
    for heading in ("3.1 Tool identification", "3.2 Inputs", "3.3 Outputs", "3.4 Human review", "Data sensitivity"):
        assert heading in log
    assert "MISSING - fill in" not in log
    passport = json.loads((tmp_path / "ai_documentation" / "ai.lock.json").read_text())
    assert passport["artifact_hashes"]["final_output_files"][0]["exists"] is True


def test_missing_fields_are_listed_and_readme_is_updated_in_place(valid_pap_dict, tmp_path: Path) -> None:
    (tmp_path / "out.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / "prompt.md").write_text("Summarize.\n", encoding="utf-8")
    pap = {**valid_pap_dict, "ai_use": {
        "used": True, "role": "summarization", "provider": "OpenAI", "model": "gpt-5", "model_metadata_source": "api_response",
        "prompts_archived": True, "raw_outputs_archived": True, "prompt_files": ["prompt.md"], "output_files": ["out.jsonl"],
        "reproducible_without_ai": True,
    }}
    (tmp_path / "pap.yaml").write_text(yaml.safe_dump(pap), encoding="utf-8")
    (tmp_path / "README.md").write_text("# My package\n\nExisting text.\n", encoding="utf-8")
    result = ae.write_replication_package(pap_path=tmp_path / "pap.yaml")
    assert {"Access method", "Access date(s)", "Final output", "Reviewer"} <= set(result.missing_fields)
    readme = (tmp_path / "README.md").read_text()
    assert readme.startswith("# My package") and readme.count(README_START) == 1
    ae.write_replication_package(pap_path=tmp_path / "pap.yaml")
    again = (tmp_path / "README.md").read_text()
    assert again.count(README_START) == 1 and again.count(README_END) == 1


def test_section3_web_interface_parameters() -> None:
    fields = dict(section3_fields({"used": True, "access_method": "web_interface"})[1][1])
    assert fields["Parameters"].startswith("Not configurable")


def test_package_cli(valid_pap_dict, tmp_path: Path) -> None:
    (tmp_path / "pap.yaml").write_text(yaml.safe_dump(valid_pap_dict), encoding="utf-8")
    result = runner.invoke(app, ["agent", "package", "--pap", str(tmp_path / "pap.yaml"), "--format", "json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["ai_use_statement"] == "No AI tools produced outputs used in this package."
