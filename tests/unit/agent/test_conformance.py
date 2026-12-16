"""Tests for the code-vs-plan conformance check and output verification."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import aesdk as ae
from aesdk.agent.conformance import check_code_conformance, plan_facts, verify_outputs
from aesdk.cli.main import app

EXAMPLE = Path(__file__).resolve().parents[3] / "docs" / "examples" / "simulated_did_training_policy"
runner = CliRunner()


@pytest.fixture
def pap() -> dict:
    return yaml.safe_load((EXAMPLE / "pap.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def proposal() -> dict:
    return json.loads((EXAMPLE / "proposal_pass.json").read_text(encoding="utf-8"))


def _codes(result) -> list[str]:
    return [f.code for f in result.findings]


@pytest.mark.parametrize(
    ("language", "code"),
    [
        ("stata", "xtset state year\nreghdfe employment_rate policy_active median_income, absorb(state year) vce(cluster state)\n"),
        ("stata", "quietly: reg employment_rate policy_active ///\n    i.state i.year, cluster(state)\n"),
        ("stata", "ivregress 2sls employment_rate (policy_active = z) i.state i.year, vce(cluster state)\n"),
        ("python", "import statsmodels.formula.api as smf\nm = smf.ols('employment_rate ~ policy_active + C(state) + C(year)', data=d)\nr = m.fit(cov_type='cluster', cov_kwds={'groups': d['state']})\n"),
        ("python", "import pyfixest as pf\nfit = pf.feols('employment_rate ~ policy_active | state + year', data=d)\n"),
        ("python", "from linearmodels.panel import PanelOLS\nr = PanelOLS.from_formula('employment_rate ~ policy_active + EntityEffects + TimeEffects', d).fit(cov_type='clustered', cluster_entity=True)\n"),
        ("r", "library(fixest)\nm <- feols(employment_rate ~ policy_active | state + year, data = d, cluster = ~state)\n"),
        ("r", "library(fixest)\nm <- feols(employment_rate ~ policy_active | state + year, data = d)\n"),
        ("r", "m <- lm(employment_rate ~ policy_active + factor(state) + factor(year), d)\nlibrary(sandwich)\ncoeftest(m, vcov = vcovCL(m, cluster = ~state))\n"),
        ("r", "m <- lm_robust(employment_rate ~ policy_active + factor(state) + factor(year), data = d, clusters = state)\n"),
    ],
)
def test_conforming_code_passes(language: str, code: str, pap: dict, proposal: dict) -> None:
    result = check_code_conformance(code, language, pap, proposal)
    assert result.status == "pass", result.explain()


@pytest.mark.parametrize(
    ("language", "code", "expected"),
    [
        ("stata", "reghdfe employment_rate policy_active, absorb(state year) vce(robust)\n", "CODE-SE-001"),
        ("stata", "reghdfe employment_rate policy_active, absorb(state year)\n", "CODE-SE-001"),
        ("stata", "reg employment_rate policy_active i.state i.year, vce(cluster county)\n", "CODE-SE-002"),
        ("stata", "reghdfe unemployment_rate policy_active, absorb(state year) vce(cluster state)\n", "CODE-OUTCOME-001"),
        ("stata", "reghdfe employment_rate median_income, absorb(state year) vce(cluster state)\n", "CODE-TREAT-001"),
        ("python", "import statsmodels.formula.api as smf\nr = smf.ols('employment_rate ~ policy_active + C(state) + C(year)', data=d).fit()\n", "CODE-SE-001"),
        ("python", "import statsmodels.formula.api as smf\nr = smf.ols('employment_rate ~ policy_active + C(state) + C(year)', data=d).fit(cov_type='HC3')\n", "CODE-SE-001"),
        ("python", "import numpy as np\nbeta = np.linalg.inv(X.T @ X) @ X.T @ y\n", "CODE-EST-002"),
        ("r", "m <- feols(employment_rate ~ policy_active | state + year, data = d, vcov = 'hetero')\n", "CODE-SE-001"),
        ("r", "m <- lm(employment_rate ~ policy_active + factor(state) + factor(year), d)\n", "CODE-SE-001"),
        ("r", "b <- solve(t(X) %*% X) %*% t(X) %*% y\n", "CODE-EST-002"),
    ],
)
def test_nonconforming_code_blocks(language: str, code: str, expected: str, pap: dict, proposal: dict) -> None:
    result = check_code_conformance(code, language, pap, proposal)
    assert result.blocked, result.explain()
    assert expected in _codes(result)


def test_missing_fixed_effects_warn(pap: dict, proposal: dict) -> None:
    result = check_code_conformance("reg employment_rate policy_active, vce(cluster state)\n", "stata", pap, proposal)
    assert result.status == "warn"
    assert _codes(result).count("CODE-FE-001") == 2


def test_no_estimation_is_informational(pap: dict, proposal: dict) -> None:
    result = check_code_conformance("print('hello')\n", "python", pap, proposal)
    assert result.status == "pass"
    assert _codes(result) == ["CODE-NONE-001"]


def test_staggered_plan_requires_modern_estimator(pap: dict, proposal: dict) -> None:
    staggered = copy.deepcopy(pap)
    staggered["did_block"]["staggered_adoption"] = True
    twfe = check_code_conformance("reghdfe employment_rate policy_active, absorb(state year) vce(cluster state)\n", "stata", staggered, proposal)
    assert "CODE-DID-001" in _codes(twfe)
    for language, code in (
        ("stata", "csdid employment_rate median_income, ivar(state) time(year) gvar(first_treat)\n"),
        ("r", "out <- att_gt(yname = 'employment_rate', tname = 'year', idname = 'state', gname = 'g', data = d)\n"),
        ("r", "m <- feols(employment_rate ~ sunab(g, year) | state + year, d, cluster = ~state)\n"),
    ):
        assert check_code_conformance(code, language, staggered, proposal).status == "pass", language


def test_sample_restrictions_are_reported(pap: dict, proposal: dict) -> None:
    result = check_code_conformance(
        "reghdfe employment_rate policy_active if year > 2016, absorb(state year) vce(cluster state)\n", "stata", pap, proposal
    )
    assert result.status == "pass"
    assert "CODE-SAMPLE-001" in _codes(result)


def test_plan_facts_reads_proposal_over_pap(pap: dict) -> None:
    facts = plan_facts(pap, {"standard_errors": "HC3", "clustering": "none"})
    assert facts["se_type"] == "robust" and facts["cluster_vars"] == []
    assert plan_facts(pap)["se_type"] == "cluster"
    assert plan_facts(pap, {"standard_errors": "not clustered"})["se_type"] == "conventional"


def test_verify_outputs(pap: dict, proposal: dict) -> None:
    stata_ok = "Number of obs = 384\n(Std. err. adjusted for 48 clusters in state)\n"
    assert verify_outputs(stata_ok, pap, proposal)["status"] == "pass"
    few = verify_outputs("(Std. err. adjusted for 12 clusters in state)\n", pap, proposal)
    assert few["status"] == "warn" and few["findings"][0]["code"] == "OUT-CLUST-001"
    wrong = verify_outputs("(Std. err. adjusted for 300 clusters in county)\n", pap, proposal)
    assert wrong["status"] == "fail" and wrong["findings"][0]["code"] == "OUT-SE-002"
    sm = verify_outputs("Covariance Type:            nonrobust\nNo. Observations:     384\n", pap, proposal)
    assert sm["status"] == "fail" and sm["facts"]["nobs"] == [384]
    fixest = verify_outputs("Standard-errors: Clustered (state) \nObservations: 384\n", pap, proposal)
    assert fixest["status"] == "pass"
    assert verify_outputs("nothing here", pap, proposal)["findings"][0]["code"] == "OUT-NONE-001"


def _example_project(tmp_path: Path) -> tuple[Path, Path]:
    pap = yaml.safe_load((EXAMPLE / "pap.yaml").read_text(encoding="utf-8"))
    pap["data"]["source"] = str(EXAMPLE / "training_policy_panel.csv")
    pap_path = tmp_path / "pap.yaml"
    pap_path.write_text(yaml.safe_dump(pap, sort_keys=False), encoding="utf-8")
    proposal_path = tmp_path / "proposal.json"
    proposal_path.write_text((EXAMPLE / "proposal_pass.json").read_text(encoding="utf-8"), encoding="utf-8")
    return pap_path, proposal_path


def test_run_blocks_nonconforming_code_and_records_it(tmp_path: Path) -> None:
    pap_path, proposal_path = _example_project(tmp_path)
    code = tmp_path / "analysis.py"
    code.write_text(
        "import pandas as pd\nimport statsmodels.formula.api as smf\n"
        f"d = pd.read_csv(r'{EXAMPLE / 'training_policy_panel.csv'}')\n"
        "print(smf.ols('employment_rate ~ policy_active + C(state) + C(year)', data=d).fit().summary())\n",
        encoding="utf-8",
    )
    blob = tmp_path / ".aesdk.json"
    result = ae.run_analysis(method="did", pap_path=pap_path, proposal=proposal_path, code_path=code, blob_path=blob)
    assert result.blocked and result.sandbox is None
    assert "CODE-SE-001" in [f.code for f in result.code_check.findings]
    events = [e["event_type"] for e in json.loads(blob.read_text())["events"]]
    assert "code_conformance" in events and "execute" not in events

    overridden = ae.run_analysis(
        method="did",
        pap_path=pap_path,
        proposal=proposal_path,
        code_path=code,
        blob_path=blob,
        code_check_override="Exploratory run requested by the PI; not reported.",
    )
    assert overridden.sandbox is not None and overridden.code_check_overridden
    assert overridden.output_check["status"] == "fail"  # summary prints nonrobust covariance
    assert overridden.status == "warn"
    events = [e["event_type"] for e in json.loads(blob.read_text())["events"]]
    assert "code_check_override" in events and events[-1] == "output_verification"


def test_run_conforming_code_verifies_output(tmp_path: Path) -> None:
    pap_path, proposal_path = _example_project(tmp_path)
    code = tmp_path / "analysis.py"
    code.write_text(
        "import pandas as pd\nimport statsmodels.formula.api as smf\n"
        f"d = pd.read_csv(r'{EXAMPLE / 'training_policy_panel.csv'}')\n"
        "m = smf.ols('employment_rate ~ policy_active + C(state) + C(year)', data=d)\n"
        "print(m.fit(cov_type='cluster', cov_kwds={'groups': d['state']}).summary())\n",
        encoding="utf-8",
    )
    result = ae.run_analysis(method="did", pap_path=pap_path, proposal=proposal_path, code_path=code, blob_path=tmp_path / ".aesdk.json")
    assert result.status == "pass", (result.code_check.explain(), result.output_check)
    assert result.output_check["facts"]["covariance_types"] == ["cluster"]


def test_check_code_cli(tmp_path: Path) -> None:
    bad = tmp_path / "bad.do"
    bad.write_text("reghdfe employment_rate policy_active, absorb(state year) vce(robust)\n", encoding="utf-8")
    result = runner.invoke(
        app,
        ["agent", "check-code", "--pap", str(EXAMPLE / "pap.yaml"), "--proposal", str(EXAMPLE / "proposal_pass.json"), "--code-file", str(bad)],
    )
    assert result.exit_code == 1 and "CODE" not in result.output.split("\n")[0]
    assert "vce(cluster state)" in result.output
    good = runner.invoke(
        app,
        ["agent", "check-code", "--pap", str(EXAMPLE / "pap.yaml"), "--proposal", str(EXAMPLE / "proposal_pass.json"),
         "--code-file", str(EXAMPLE / "exec_code.py"), "--format", "json"],
    )
    assert good.exit_code == 0 and json.loads(good.output)["code"]["status"] == "pass"


def test_check_code_logs_to_audit_trail(tmp_path: Path) -> None:
    pap_path, proposal_path = _example_project(tmp_path)
    ae.prepare(pap_path=pap_path, proposal=proposal_path, blob_path=tmp_path / ".aesdk.json")
    bad = tmp_path / "analysis.do"
    bad.write_text("reghdfe employment_rate policy_active, absorb(state year) vce(robust)\n", encoding="utf-8")
    report = ae.check_code(pap_path=pap_path, proposal=proposal_path, code_path=bad)
    assert report["logged_to"].endswith(".aesdk.json")
    events = json.loads((tmp_path / ".aesdk.json").read_text())["events"]
    assert events[-1]["event_type"] == "code_conformance" and events[-1]["payload"]["status"] == "block"
    from aesdk.trace.blob import ReplicationBlob

    assert ReplicationBlob.load(tmp_path / ".aesdk.json").verify_integrity()[0]


def test_agent_run_cli_prints_analysis_output(tmp_path: Path) -> None:
    pap_path, proposal_path = _example_project(tmp_path)
    code = tmp_path / "analysis.py"
    code.write_text("print('RESULT 42')\n", encoding="utf-8")
    result = runner.invoke(
        app,
        ["agent", "run", "--method", "did", "--pap", str(pap_path), "--proposal", str(proposal_path),
         "--code-file", str(code), "--blob", str(tmp_path / ".aesdk.json")],
    )
    assert "--- analysis output ---" in result.output and "RESULT 42" in result.output
