import json

import pytest

from aesdk.agent.report import write_workflow_report


def test_report_links_follow_blob_from_separate_output_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "study"
    folder.mkdir()
    (folder / "pap.yaml").write_text("ai_use: {model: test-model}", encoding="utf-8")
    (folder / "ai.lock.json").write_text(json.dumps({"status": "block"}))
    (folder / "data #1.csv").touch()
    blob = folder / ".aesdk.json"
    events = [
        {"event_type": "init", "payload": {"pap_path": "pap.yaml"}},
        {"event_type": "execute", "payload": {"artifacts": {"output": "data #1.csv"}}},
    ]
    blob.write_text(json.dumps({"events": events}), encoding="utf-8-sig")
    report = write_workflow_report(blob_path="study/.aesdk.json", output_path="reports/index.html")
    html = report.read_text(encoding="utf-8")
    assert html.count('href="../study/data%20%231.csv"') == 2
    assert "test-model" in html
    assert "blocked item" in html


@pytest.mark.parametrize("event", ["propose_model", "validate"])
def test_report_does_not_reuse_previous_run(tmp_path, event):
    blob = tmp_path / ".aesdk.json"
    events = [
        {"event_type": "validate", "payload": {"status": "pass"}},
        {"event_type": "execute", "payload": {"status": "pass", "language": "old-language"}},
        {"event_type": event, "payload": {"status": "pass"}},
    ]
    blob.write_text(json.dumps({"events": events}))
    html = write_workflow_report(blob_path=blob).read_text(encoding="utf-8")
    assert "old-language" not in html
    assert "<td>execute</td>" in html
    expected = "No passing validation" if event == "propose_model" else "No successful execution"
    assert expected in html


def test_report_preserves_blob(tmp_path):
    blob = tmp_path / ".aesdk.json"
    blob.write_text("{}")
    with pytest.raises(ValueError, match="separate"):
        write_workflow_report(blob_path=blob, output_path=blob)
    assert blob.read_text() == "{}"


def test_report_checks_hash_chain_before_summarizing_success(tmp_path):
    from aesdk.trace.blob import ReplicationBlob

    path = tmp_path / ".aesdk.json"
    blob = ReplicationBlob("study", tmp_path / "pap.yaml", {})
    blob.record("validate", {"status": "pass"})
    blob.record("execute", {"status": "block"})
    data = blob.to_dict()
    path.write_text(json.dumps(data))
    report = write_workflow_report(blob_path=path)
    assert "Event hashes and ordering match" in report.read_text(encoding="utf-8")

    data["events"][1]["payload"]["status"] = "pass"
    path.write_text(json.dumps(data))
    html = write_workflow_report(blob_path=path).read_text(encoding="utf-8")
    assert "event chain failed verification" in html
    assert "Event 1 hash mismatch" in html
    assert "Validation and execution passed" not in html


@pytest.mark.parametrize("data", [[], {}, {"events": [None]}, {"events": [{"payload": []}]}])
def test_invalid_report_input_leaves_destination_untouched(tmp_path, data):
    blob = tmp_path / "record.json"
    blob.write_text(json.dumps(data))
    output = tmp_path / "report.html"
    output.write_text("existing")
    with pytest.raises(ValueError, match="events list|timeline row"):
        write_workflow_report(blob_path=blob, output_path=output)
    assert output.read_text() == "existing"
