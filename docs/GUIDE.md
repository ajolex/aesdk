# AESDK Full Guide

AESDK helps economics research assistants, applied researchers, and faculty use AI coding tools more safely when writing econometric analysis code.

The basic problem is simple: AI agents can write Python, R, or Stata-like analysis code quickly, but they can also choose the wrong estimator, skip required diagnostics, use the wrong standard errors, or cite methods loosely. AESDK gives the agent a checklist grounded in econometrics before it writes or runs code.

Think of AESDK as a research-methods preflight:

- What design is this? OLS, IV, DiD, panel fixed effects, RDD?
- What assumptions must be stated?
- What diagnostics should be planned?
- What standard errors or clustering choices are required?
- Should the proposed analysis be allowed to run?
- Can we leave behind a reproducible audit trail?

AESDK is not a replacement for judgment, supervision, or peer review. It is a guardrail that makes AI-assisted analysis less ad hoc.

## Who This Is For

AESDK is designed for:

- economics RAs using AI agents to draft analysis code
- professors supervising empirical projects
- applied researchers who want pre-analysis discipline in AI-assisted workflows
- teams that need reproducible, auditable research pipelines

You do not need to be a software engineer to benefit from it. The intended workflow is: install AESDK once, add a short instruction to `AGENTS.md` or `CLAUDE.md`, and make the AI agent call AESDK before it writes analysis code.

## What AESDK Does

AESDK currently provides:

- method guidance for common econometric workflows, including OLS/CEF, IV/2SLS, panel fixed effects, DiD, randomized controlled trials/experimental methods, RDD, matching, synthetic control, nonlinear DiD, GMM, limited dependent variable models, time series, maximum likelihood estimation, double/debiased machine learning, structural/BLP estimation, nonparametric/semiparametric estimation, Bayesian econometrics, and ARCH/GARCH volatility models
- pre-analysis plan checks
- proposal validation with `pass`, `warn`, or `block`
- data-aware preflight that reads the declared dataset and cross-checks the PAP against it (missing variables, undeclared staggered adoption, few clusters, singleton clusters, missingness, no-variation regressors)
- AI-agent context packets that explain the relevant assumptions and diagnostics
- governed execution that refuses to run blocked analysis code
- governed execution for Python scripts, Stata `.do` files, and R scripts
- reproducibility records through an `.aesdk.json` audit file
- task/prompt intake helpers that draft a reviewable `pap.yaml` and `proposal.json` and create the required `.aesdk.json` audit file
- HTML workflow reports that supervisors can inspect without reading raw JSON
- AI Replicability Passports for archived prompts, raw outputs, model metadata, AI-generated code, and AI-derived variables
- replay checks for recorded execution
- enforced online citation/source integrity checks for agent-generated research text
- coding-agent hooks that *enforce* the methods check (Claude Code): estimation code that skips preflight is denied, and prompts and session transcripts are archived automatically
- Agent Skills generated from every method pack, a Claude Code plugin and marketplace, and an independent methods-reviewer subagent
- an MCP server with read-only tool annotations, typed results, resources, prompts, and a one-click Claude Desktop bundle (`aesdk.mcpb`)
- reproducible AI-derived variables: `aesdk.llm.ResearchLLM` archives every model call (served model, request id, schema, batch id) for the AI passport

The method guidance is compact and paraphrased. It is meant to guide agents, not to redistribute textbooks.

## A Typical RA Workflow

Suppose an RA asks an AI agent:

> Estimate whether a state-level job-training subsidy affected county employment using panel data.

Without AESDK, the agent may immediately write a regression. With AESDK, the agent first runs a preflight check.

```bash
aesdk agent context --method did
aesdk agent preflight --method did --pap pap.yaml --proposal proposal.json --conformance strict
```

If the proposed analysis uses panel DiD with non-clustered standard errors, AESDK blocks it before code runs. If the proposal is acceptable, the agent can proceed.

## Install

Install AESDK before adding AESDK commands to `AGENTS.md`, `CLAUDE.md`, or another agent instruction file. If the package is not installed, the agent will usually report `aesdk` as missing when it tries to run preflight.

For local development from this repository:

```bash
pip install -e .
```

From PyPI:

```bash
pip install aesdk
```

Then get set up in one step. This verifies the install, saves the ready-made
assistant instructions into your project, and prints a plain-language "you're
ready" summary — no other commands to learn:

```bash
aesdk setup
```

If you are not a programmer, that is the only command you (or your assistant)
need. Check that the command is available:

```bash
aesdk methods list
```

If your shell cannot find `aesdk` after installation, use the Python module entry point or install with the same Python interpreter your agent uses:

```bash
python -m pip install aesdk
python -m aesdk methods list
```

## Use AESDK From Python

AI agents can use the top-level Python API:

```python
import aesdk as ae

intake = ae.intake_prompt(
    prompt="Estimate whether a randomized rollout affected county employment with an event-study design.",
    method="did",
    output_dir=".",
    outcome="employment",
    treatment="treated",
    unit="county",
    time="year",
)

prepared = ae.prepare(
    pap_path=intake.pap_path,
    proposal=intake.proposal_path,
    blob_path=".aesdk.json",
)

gate = ae.preflight(
    method="did",
    pap_path=intake.pap_path,
    proposal=intake.proposal_path,
    conformance="strict",
)

if gate.blocked:
    raise RuntimeError(gate.explain())

run = ae.run_analysis(
    method="did",
    pap_path=intake.pap_path,
    proposal=intake.proposal_path,
    code_path="analysis.do",
    blob_path=".aesdk.json",
    timeout_seconds=300,
)

report_path = ae.write_workflow_report(blob_path=run.blob_path, output_path="workflow.html")
```

The important rule is: if `gate.blocked` is true, the agent should stop and explain why. Drafted intake files still need researcher review before they are treated as binding.

## Use AESDK From The Command Line

These commands are useful in an AI-agent workflow:

```bash
aesdk agent doctor
aesdk agent context --method did
aesdk agent context --method did --depth full
aesdk agent preflight --method did --pap pap.yaml --proposal proposal.json --conformance strict
aesdk agent draft-pap --method did --goal "Estimate policy effects" --data panel.csv --outcome y --treatment treated --unit state --time year --output pap.yaml
aesdk agent intake --task <task-file.pdf> --method did --output-dir .
aesdk agent intake --prompt "Estimate the policy effect with a DiD event-study design." --method did --output-dir .
aesdk agent prepare --prompt "Estimate the policy effect with a DiD event-study design." --method did --output-dir .
aesdk agent prepare --method did --pap pap.yaml --proposal proposal.json --output-dir .
aesdk agent ai-passport --pap pap.yaml --proposal proposal.json --output ai.lock.json
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.py
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.do --language stata
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.R --language r
aesdk agent report --blob .aesdk.json --output workflow.html
```

If the console command is unavailable, try `python -m aesdk agent doctor` in the project environment. The `aesdk_version` field identifies the code Python loaded. If `installed_version` differs, check the active environment and `PYTHONPATH` before running an analysis.

You can save a report in a separate folder with `--output reports/workflow.html`. Keep the project files in place so the links continue to work. The summary shows validation and execution for the latest proposal. After a new validation, an earlier execution remains in the timeline only. The report checks the recorded event hashes and their order. Use `aesdk audit verify-signature` separately to verify a signed blob.

You can also print ready-to-use agent instructions:

```bash
aesdk agent template --target AGENTS.md
aesdk agent template --target CLAUDE.md
```

## Add This To AGENTS.md Or CLAUDE.md

You do not need to hand-write these instructions. Generate the ready-made file
and save it in your project:

```bash
aesdk agent template --target AGENTS.md   # for most AI coding agents
aesdk agent template --target CLAUDE.md   # for Claude / Claude Code
```

Both bundled templates are written for a **non-technical audience** — research
analysts, associates, faculty, and economists who do not run terminal commands.
They instruct the AI assistant to do all the technical work itself (run the
AESDK commands, draft and update the record files, run the analysis) and to
translate everything into plain research language: ask plain-English questions
instead of field names, never dump JSON or terminal output, and explain any
issue like a careful senior RA — what the concern is, why it matters, and what
to do next.

If you are not a programmer, the only thing you need to do is keep this file in
your project and, if AESDK is not installed yet, ask your assistant: "Please set
up AESDK for me." The assistant handles the rest and keeps the methods check
running quietly in the background before any analysis code is written or run.

## Enforce AESDK In Coding Agents (Hooks, Skills, Plugin)

Instructions in `AGENTS.md`/`CLAUDE.md` only work if the agent follows them.
AESDK can also enforce the workflow from outside the model.

**Claude Code plugin (recommended).** In Claude Code:

```text
/plugin install aesdk --marketplace ajolex/aesdk
```

(or `/plugin marketplace add ajolex/aesdk`, then `/plugin install aesdk@aesdk`).
The plugin needs the Python package (`pip install "aesdk[mcp]"`) and bundles:

- **Hooks.** Running an estimation script directly (`python analysis.py`,
  `Rscript model.R`, `stata -b do main.do`, heredoc writes included) is denied
  with a message telling the agent to use `aesdk agent run`. Writing estimation
  code is denied until a non-blocking methods check is recorded in
  `.aesdk.json`. Each researcher prompt is appended to `.aesdk/prompts.jsonl`,
  and each session transcript is archived to `.aesdk/sessions/` with a summary
  of the models actually used, tools, MCP servers, subagents, and compaction.
- **Skills.** `aesdk-workflow` plus one `aesdk-<method>` skill per method, loaded
  only when relevant.
- **Subagent.** `aesdk-methods-reviewer` checks the plan and code in its own
  context, so the agent is not the only reviewer of its own work.
- **Commands.** `/aesdk-check` and `/aesdk-report`.
- **MCP tools.** The AESDK MCP server.

**Without the marketplace:** `aesdk setup --claude` installs the same hooks,
skills, subagent, and commands into the project's `.claude/` folder. Use
`aesdk setup --skills` to also write `.agents/skills/` for other agents that read
Agent Skills, or `aesdk hooks install` for hooks only.

Set `AESDK_HOOK_MODE=warn` to warn instead of deny, or `off` to disable. Set
`AESDK_ARCHIVE_PROMPTS=0` / `AESDK_ARCHIVE_SESSIONS=0` to stop archiving. The
`.aesdk/` folder can contain the researcher's prompts: keep it under the same
data-handling rules as the project, and do not commit it to a public repository
if prompts mention confidential data.

### Gemini CLI and GitHub Copilot

The same hooks work in Gemini CLI and GitHub Copilot (CLI and cloud agent). AESDK
reads each agent's hook input and answers in that agent's format:

```bash
aesdk setup --gemini      # .gemini/settings.json hooks + .agents/skills
aesdk setup --copilot     # .github/hooks/aesdk.json + .agents/skills
aesdk hooks install --agent all
```

Copilot CLI also reads a repository's `.claude/settings.json` and Claude Code
plugins, so `aesdk setup --claude` covers it too. Gemini CLI reads skills from
`.agents/skills/`, which `--gemini`, `--copilot`, and `--skills` write.

## Code-Vs-Plan Check

Preflight checks what the plan *declares*. Agents that run and revise their own code
make fewer visible errors but more silent ones: the code clusters at a different
level, drops a fixed effect, regresses a different outcome, or quietly replaces the
estimation library with hand-written matrix algebra. AESDK reads the code and
compares it with the plan:

```bash
aesdk agent check-code --pap pap.yaml --proposal proposal.json --code-file analysis.do
aesdk agent check-code --pap pap.yaml --proposal proposal.json --code-file analysis.R --output results.log
```

It recognizes common estimation commands in Python (statsmodels, pyfixest,
linearmodels), R (fixest, `lm`/`glm` with sandwich, estimatr, lfe, plm, did), and Stata
(`regress`, `areg`, `reghdfe`, `xtreg`, `ivregress`, `ivreg2`, `logit`/`probit`,
`csdid`, `did_imputation`, and more), and checks each estimation's outcome,
treatment, fixed effects, standard errors, and cluster variable. It also requires a
heterogeneity-robust estimator (for example `csdid`, `did::att_gt`, `fixest::sunab`)
when the plan registers staggered adoption, and reports sample restrictions for
review. When it finds no estimation command it says so instead of passing silently.

`aesdk agent run` repeats this check before running and blocks code that doesn't
match the plan. A block can be overridden only with a written justification
(`--code-check-override "..."`), which is recorded in `.aesdk.json`. After the run,
AESDK reads the printed results and the Stata log, confirms the reported covariance
type, cluster variable and number of clusters, and warns when there are too few
clusters for cluster-robust inference.

## Replication Packages And The AI Use Statement

```bash
aesdk agent package --pap pap.yaml --proposal proposal.json
```

This follows the [World Bank AI reproducibility guidelines](https://github.com/worldbank/wb-reproducible-research-repository)
and the AEA Data Editor README structure:

- **AI only helped write code:** the README gets a one-line disclosure ("Code was
  developed with the assistance of ..."). The scripts are the auditable output.
- **An AI output appears in the findings, tables, or exhibits** (classifications,
  extracted data, summaries, drafted text): AESDK writes
  `ai_documentation/ai_log.md` with every Section 3 field (tool, model, provider,
  access method and dates, language, system and user prompts, input data,
  parameters, processing structure, raw and final outputs, changes, human review),
  the AI passport (`ai_documentation/ai.lock.json`), and an AI Use Statement in the
  README, for example: *"The eligibility classification in Table 3 was generated
  using claude-opus-5-5 (Anthropic, accessed 2026-12-01) via the API. Full
  documentation ... is in `ai_documentation/ai_log.md`."*

Fields AESDK can't know are marked `MISSING - fill in`. With no README, AESDK writes
an AEA-style skeleton prefilled from the plan and audit trail (design, data source,
software, recorded seeds). On re-runs it updates only the AI Use Statement.
`ResearchLLM` fills the API-side fields (access method, dates, max tokens,
processing structure, system prompts) automatically. Rule `AI-REP-034` warns when an
AI output in the product lacks access, final-output, or validation documentation.

## Use AESDK From Chat (ChatGPT or Claude)

Most researchers start in a chat window (ChatGPT or Claude) rather than a coding
agent. AESDK works there too, at three levels:

```bash
aesdk chat-guide --target chatgpt   # paste-in preset for a ChatGPT Custom GPT / chat
aesdk chat-guide --target claude    # paste-in preset for a Claude Project / chat
aesdk chat-guide --target mcp       # connect AESDK to Claude as an MCP connector
```

- **Advisory (zero setup):** paste the `chatgpt` or `claude` preset into a Custom
  GPT, a Claude Project, or your first message. The assistant then follows AESDK's
  workflow and guardrails and explains issues in plain language. Because nothing
  executes, treat its verdicts as a knowledgeable review, not enforcement.
- **Enforced via code interpreter:** in ChatGPT Advanced Data Analysis or Claude's
  code tool, upload your data (and, for ChatGPT's offline sandbox, the AESDK wheel),
  and the assistant runs `aesdk` for real pass/warn/block results.
- **Enforced via MCP (recommended for Claude):** run AESDK as a local Model Context
  Protocol server so Claude can call the real checks from a chat window, with your
  data staying on your machine. Full steps are below.

### Connect AESDK to Claude via MCP (two commands)

Run these in a terminal **on your own computer** — not inside a web chat's code
tool. The claude.ai web sandbox is a temporary container with no Claude Desktop,
so wiring it up there connects nothing (and `aesdk connect-claude` will warn you
if it can't find Claude Desktop). This runs entirely on your machine; no data is
sent anywhere. There is no JSON to edit — the second command finds and updates
Claude Desktop's config for you (merging with anything already there, and backing
up the old file first):

```bash
pip install "aesdk[mcp]"   # install the MCP tools
aesdk connect-claude       # wire AESDK into Claude Desktop
```

Then fully quit and reopen Claude Desktop, and in a chat say: *"Use AESDK to check
my study design before we write any code."* Claude can now call `list_methods`,
`method_context`, `draft_plan`, `preflight`, `scan_data`, `check_ols`,
`prepare_record`, `workflow_report`, and `ai_passport`, and explains the
pass/warn/block result in plain language. `check_code` checks analysis code against
the plan, and `replication_package` writes the AI Use Statement. In clients that
support MCP Apps, `preflight` and `check_code` results appear as an interactive
pass/warn/block card in the chat. Use `aesdk connect-claude --dry-run` to preview the
change first.

**One-click alternative:** `aesdk mcpb` writes `aesdk.mcpb`, a Claude Desktop
extension. Double-click it (or drag it into Settings > Extensions) and Claude
Desktop installs AESDK itself; a team lead can build it once and share the file.

The checking tools are marked read-only, so clients can run them without asking
each time. Results are typed (structured output). When `draft_plan` lacks the
outcome, treatment, unit, or time variable, it asks the researcher directly if the
client supports MCP elicitation. Method guardrails are also exposed as resources
(`aesdk://methods/did`), with a `design_review` prompt. The server works with MCP
Python SDK 1.12+ and 2.x. For an organization-hosted endpoint, run
`aesdk mcp --transport streamable-http` behind your own authentication; add
`--stateless` (MCP 2026-07-28 stateless core, SDK 2.x) to run several instances behind
a load balancer.

<details>
<summary>Prefer to edit the config yourself?</summary>

Open Claude Desktop's **Settings → Developer → Edit Config**
(`claude_desktop_config.json`) and add an `aesdk` entry, then restart:

```json
{
  "mcpServers": {
    "aesdk": {
      "command": "python",
      "args": ["-m", "aesdk", "mcp"]
    }
  }
}
```

`aesdk chat-guide --target mcp` prints this and the auto-connect steps at any time.
</details>

On **claude.ai** (web), add a custom connector only if your organization hosts a
trusted internal AESDK endpoint; because econometrics data is often confidential,
prefer the local Claude Desktop setup above. Code execution is intentionally
**not** exposed over MCP — chat gets the guardrails and diagnostics, while
governed execution stays in the CLI.

## Worked Example

The repository includes a simulated DiD example:

```bash
python docs/examples/simulated_did_training_policy/generate_data.py
aesdk agent preflight --method did --pap docs/examples/simulated_did_training_policy/pap.yaml --proposal docs/examples/simulated_did_training_policy/proposal_pass.json --conformance strict
aesdk agent run --method did --pap docs/examples/simulated_did_training_policy/pap.yaml --proposal docs/examples/simulated_did_training_policy/proposal_pass.json --code-file docs/examples/simulated_did_training_policy/exec_code.py --blob docs/examples/simulated_did_training_policy/.aesdk.json
aesdk agent report --blob docs/examples/simulated_did_training_policy/.aesdk.json --output docs/examples/simulated_did_training_policy/workflow.html
```

The same example intentionally includes a bad proposal:

```bash
aesdk agent preflight --method did --pap docs/examples/simulated_did_training_policy/pap.yaml --proposal docs/examples/simulated_did_training_policy/proposal_blocked.json --conformance strict
```

AESDK blocks it because the proposal uses an invalid inference choice for panel DiD.

## Stata And R Support

AESDK can gate and run Stata `.do` files and R scripts after preflight passes:

```bash
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.do
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.R
```

The language is inferred from `.do`, `.R`, or `.r`, or can be set with `--language stata` or `--language r`. Longer jobs can use `--timeout-seconds`. AESDK runs Stata in batch mode through a local licensed Stata installation and runs R through `Rscript`. If the runtimes are not on `PATH`, set:

```bash
AESDK_STATA="C:\Program Files\Stata18\StataMP-64.exe"
AESDK_R="C:\Program Files\R\R-4.5.0\bin\Rscript.exe"
```

Python, Stata, and R execution record `language=...` in the `.aesdk.json` audit file. When code does not already declare a seed, AESDK uses a date seed (`yyyymmdd`) and records it in the execution artifacts: Python seeds `random` and NumPy when available, Stata prepends `set seed yyyymmdd`, and R prepends `set.seed(yyyymmdd)`. If the researcher already declared a seed, AESDK preserves it and records that it was not injected. Stata logs are captured as execution artifacts when available, so the HTML workflow report can point reviewers to the actual run log. The Stata guard blocks shell escapes and destructive commands such as `shell`, `!`, `erase`, `rm`, and package/network installs. The R guard blocks shell calls, file deletion helpers, package installs, network `source`/`url` helpers, and `library()`/`require()` calls outside the AESDK R package allowlist. Python and R recipe packages are checked against the sandbox allowlists, so bundled recipes and governed execution stay aligned.

Human-in-the-loop and human-intervention evidence works the same for Stata and R. For a Stata workflow, list the AI draft `.do`, final `.do`, and `review/human_code_diff.patch`; for an R workflow, list the AI draft `.R`, final `.R`, and the same patch or manual-change note. AESDK hashes these evidence files in the AI passport and blocks a claimed human code modification if the diff records no actual textual code change.

## AI Replicability Passport

AESDK treats AI use as acceptable only when the work can be reproduced from archived artifacts without needing the same live AI model later. Add an `ai_use` block to the PAP or proposal when AI materially shapes the work:

```yaml
ai_use:
  used: true
  role: code_generation
  languages: ["stata"]
  provider: OpenAI
  agent_tool: Codex
  model_metadata_source: agent_unavailable
  model_metadata_unavailable_reason: The coding agent transcript did not expose the underlying model id.
  runtime_metadata_files: ["codex_runtime.json"]
  temperature: 0
  prompts_archived: true
  raw_outputs_archived: true
  human_in_loop: true
  human_interaction_files: ["review/followup_transcript.md"]
  human_modified_code: true
  ai_code_draft_files: ["ai_outputs/analysis_ai.do"]
  human_intervention_files: ["review/human_code_diff.patch"]
  human_reviewed: false
  review_status: not_reviewed
  reproducible_without_ai: true
  live_model_required: false
  ai_output_used_as_data: false
  prompt_files: ["prompts/analysis_prompt.md"]
  output_files: ["ai_outputs/code_response.md"]
  code_files: ["analysis.do"]
```

Then write the passport:

```bash
# Run the one that matches the AI tool used for this analysis.
aesdk agent codex-runtime --output codex_runtime.json
# or: aesdk agent claude-runtime --output claude_runtime.json
# or: aesdk agent copilot-runtime --output copilot_runtime.json
aesdk agent ai-passport --pap pap.yaml --proposal proposal.json --output ai.lock.json
```

The passport records model/tool metadata and hashes archived prompt/output/input/code files. `model` is for the underlying model id, while `agent_tool` is for the coding agent or editor, such as Codex, Claude Code, VS Code, or OpenCode. Every AI-use record must state `model_metadata_source`. If the coding agent does not expose the underlying model id, say so with `model_metadata_source: agent_unavailable`, name the tool in `agent_tool`, explain the limitation in `model_metadata_unavailable_reason`, and archive an existing runtime metadata file; do not put the tool name in `model`. AESDK can write runtime snapshots for Codex, Claude Code, and Copilot in VS Code. These commands record the local client or extension version when available, surface, repository name and commit SHA, session model and reasoning settings from explicit overrides or local config/settings, approval or permission policy, sandbox mode, config sources checked, and timestamp.

If AI generated analysis code, declare the language and list the final reviewed code files in `code_files`; this applies equally to Python `.py`, R `.R`, and Stata `.do` workflows. AESDK checks that declared languages match the archived code extensions, so a passport cannot claim Stata while only hashing an R script. If a human asked follow-up questions or corrected the agent, set `human_in_loop: true` and archive a non-empty transcript or comment trail in `human_interaction_files`. If a human manually changed AI-generated code, set `human_modified_code: true`, archive the AI draft in `ai_code_draft_files`, and archive a non-empty patch or change note in `human_intervention_files`.

AESDK can create the code-intervention patch:

```bash
aesdk agent interaction-log --output review/followup_transcript.md --speaker human --message "Please justify the clustering level." --source chat
aesdk agent review-diff --ai-code ai_outputs/analysis_ai.do --final-code analysis.do --output review/human_code_diff.patch
```

These fields do not automatically count as final human review. `human_reviewed: true` still requires review status and non-empty review evidence files; agent-only runs should leave it false until a researcher actually reviews the work. AESDK blocks workflows that require a live AI model for replication, and it blocks AI-derived data when raw AI outputs are not archived.

### Agent sessions in the passport

Coding-agent work is now long, multi-turn, and tool-using, so the passport records
more than one prompt and one model:

- `ai_use` accepts `reasoning_effort`, `agent_autonomy`
  (`manual_approval`, `auto_accept_edits`, `autonomous`, `cloud_autonomous`),
  `session_files`, `memory_files` (CLAUDE.md, AGENTS.md, and other agent memory
  in effect), `mcp_servers`, `subagents_used`, `context_compacted`,
  `web_tools_used`, `computer_use`, `batch_ids`, and
  `structured_output_schema_files`. `model_metadata_source: transcript` is
  allowed.
- Prompts and transcripts archived by the hooks under `.aesdk/` are picked up
  automatically. Run `aesdk agent capture-session` to archive a session by hand.
- The passport compares declarations with the archived sessions. It flags a
  declared model that never ran, undeclared MCP servers, subagents, compaction or
  web tools, and an autonomous permission mode without `agent_autonomy`.
  Autonomous work without human review is a warning (rule `AI-REP-030`).
- `aesdk agent claude-runtime` reads the model that actually ran from the session
  transcript, which reflects `/model` switches and fallbacks, instead of the
  configured default.

### Reproducible AI-derived variables

When an LLM codes, classifies, or extracts data, use `aesdk.llm.ResearchLLM` so
every call is archived and the passport can verify it:

```python
from aesdk.llm import AnthropicAdapter, ResearchLLM

llm = ResearchLLM(AnthropicAdapter(effort="high"), archive_dir="ai_archive")
schema = {"type": "object", "properties": {"eligible": {"type": "boolean"}},
          "required": ["eligible"], "additionalProperties": False}
row = llm.generate(f"Is this applicant eligible? {text}", schema=schema, record_id=applicant_id)
row.structured  # {"eligible": True}

# Large jobs: Message Batches (50% cheaper), archived the same way
batch_id = llm.submit_batch({rid: f"Is this applicant eligible? {t}" for rid, t in rows}, schema=schema)
results = llm.collect_batch(batch_id)

pap["ai_use"] = llm.ai_use(role="text_classification", ai_derived_variables=["eligible"],
                           input_files=["applications.csv"], qa_sample_plan="...", sensitivity_plan="...")
```

`ai_archive/calls.jsonl` holds each prompt, the model that actually served it,
the provider request id, the stop reason, the parsed output, and the raw
response. Output schemas are saved under `ai_archive/schemas/`. The Anthropic
adapter defaults to `claude-opus-5-5` and turns on server-side refusal fallbacks
(`fallbacks="default"`). The served model is recorded per row, so pass
`fallbacks=None` if every record must come from one model. `OpenAIAdapter`
requires an explicit model id. Install with `pip install "aesdk[llm]"`.

## Data-Aware Preflight

The rule engine validates what the researcher or agent *declares* in the PAP and proposal. That leaves a gap: an agent can declare `staggered_adoption: false` on genuinely staggered data, name an outcome column that does not exist, or cluster standard errors on a variable with only a handful of clusters, and the declaration-only rules will pass it.

Data-aware preflight closes that gap. When the PAP declares a readable dataset (via `data.source`) or you pass `--data`, AESDK reads the data and cross-checks the declared structure against it. Each check maps to a documented econometric failure mode:

- **DATA-VARS-001/002/003** — the declared outcome, treatment, unit, time, running, assignment, instrument, and mandatory-covariate names must exist as columns. A missing outcome or treatment variable is a hard block; constructed expressions such as `log(income)` or `i.year` are recognized and skipped so real regressors are not misflagged.
- **DATA-DID-001/002** — detects the number of treatment-adoption cohorts. If the data are staggered but `did_block.staggered_adoption` is not set, AESDK flags the two-way fixed-effects negative-weighting trap (Goodman-Bacon 2021; Callaway & Sant'Anna 2021).
- **DATA-CLUST-001** — warns when clustering yields fewer than ~42 clusters and recommends wild-cluster-bootstrap inference (Cameron & Miller 2015).
- **DATA-CLUST-002** — flags singleton clusters that distort cluster-robust variance and fixed-effects degrees of freedom (Correia 2015).
- **DATA-MISS-001** — warns on high missingness (>20%) of a core variable.
- **DATA-COLLIN-001** — flags declared variables with no variation (collinear with the intercept, or a constant outcome/treatment).
- **DATA-TREAT-001** — notes when the treatment is non-binary for a method that targets a binary-treatment estimand.

Run it standalone or as part of preflight:

```bash
aesdk agent scan-data --method did --pap pap.yaml
aesdk agent scan-data --method did --pap pap.yaml --data panel.csv --format json
aesdk agent preflight --method did --pap pap.yaml --proposal proposal.json --conformance strict
aesdk agent preflight --method did --pap pap.yaml --proposal proposal.json --no-scan-data
```

From Python:

```python
import aesdk as ae

scan = ae.scan_data(method="did", pap=pap_dict, proposal=proposal_dict, data_path="panel.csv")
print(scan.profile.adoption_cohorts, scan.profile.n_clusters)
for finding in scan.findings:
    print(finding.rule_id, finding.severity.value, finding.message)
```

The scan is **safe by design**: if the dataset cannot be located or read, no findings are produced and preflight behaves exactly as before. Advisory data checks (few clusters, singletons, missingness, no variation) never turn a passing workflow into a block; only a missing core variable and a staggered-adoption mismatch gate. AESDK reads local data files (`.csv`, `.tsv`, `.dta`, `.parquet`, `.feather`, `.xlsx`) and derives structural facts only; it does not modify the data or send it anywhere.

### OLS Assumption Checker (Wooldridge)

For `ols_cef`, AESDK fits the declared linear model on the data and runs a ten-item assumption checklist grounded in Wooldridge, *Introductory Econometrics: A Modern Approach*. It is honest about what data can and cannot show: the diagnostics that can be tested are tested, and the two assumptions that cannot be tested from data alone are reported as declaration items rather than given a false "pass".

| # | Assumption | Wooldridge | How AESDK checks it |
|---|---|---|---|
| 1 | Linear in parameters (functional form) | MLR.1 | Ramsey RESET test |
| 2 | Random sampling / independent observations | MLR.2 | declaration-only (notes duplicates) |
| 3 | No perfect collinearity | MLR.3 | matrix rank + VIF |
| 4 | Zero conditional mean (exogeneity) | MLR.4 | declaration-only (untestable) |
| 5 | Homoskedasticity | MLR.5 | Breusch-Pagan + White |
| 6 | No serial correlation (time-ordered data) | TS.5 | Breusch-Godfrey + Durbin-Watson |
| 7 | Normality of errors | MLR.6 | Jarque-Bera (CLT-softened when n is large) |
| 8 | No unduly influential observations | Ch. 9 | Cook's distance + leverage |
| 9 | Sufficient observations for the parameters | — | n vs k / rank |
| 10 | Inference matches the error structure | Ch. 8/12 | robust/clustered SE vs detected heteroskedasticity or dependence |

```bash
aesdk agent check-ols --pap pap.yaml --data cross_section.csv
```

```python
import aesdk as ae

report = ae.ols_assumption_report(df, outcome="y", regressors=["treated", "income"],
                                  structure="cross-section", standard_errors="conventional")
for check in report.checks:
    print(check.wooldridge, check.name, check.status)
```

When run inside preflight, detected violations (e.g. heteroskedasticity with non-robust standard errors, functional-form misspecification, perfect collinearity) become `DATA-OLS-*` findings.

## Method Protocols

To see what AESDK tells an agent about a method:

```bash
aesdk methods list
aesdk methods show did
aesdk methods packs
aesdk methods pack did --format yaml
aesdk methods curriculum --format yaml
aesdk methods sources did --format yaml
aesdk rules list --format text
aesdk sources inventory --format yaml
aesdk sources software --format yaml
```

AESDK now has two knowledge layers:

- **method protocols**, which are compact guardrails used by preflight checks
- **Real Knowledge Packs**, which add estimator decision trees, assumptions, required inputs, diagnostics, failure modes, code recipes, reporting checklists, source anchors, and maturity labels

The governance layer is organized around a standard econometrics curriculum:

- **Foundations (The Mechanics)**: probability/statistics review, simple and multiple regression, Gauss-Markov assumptions, omitted variable bias, inference, and functional forms
- **The Identification Pivot**: dummy variables, heteroskedasticity-robust inference, IV/2SLS, simultaneity, and limited dependent variable models
- **Theoretical and Micro-foundations**: matrix OLS, asymptotics, MLE, GMM, panel fixed effects/random effects, and time-series dynamics
- **Advanced Empirical Research**: potential outcomes, randomized controlled trials and field experiments, DiD, RDD, matching, synthetic control, nonlinear DiD, structural/BLP-style modeling, and double machine learning

Each method protocol now declares its curriculum stage and topic tags, so an AI agent can see where a method sits in the larger econometrics sequence before it writes code.

Governance files and knowledge packs are organized by econometric topic or method, not by textbook author. Textbooks and papers remain registered as sources inside the rule or pack, but the file identity is the research decision being governed: `did`, `iv_2sls`, `panel_inference`, `citation_integrity`, and the method pack ids. This is deliberate: it helps AI agents treat sources as evidence rather than inventing author-specific doctrine.

Every bundled method pack now has an executable governance rule file. AESDK currently ships 146 executable rules across OLS/CEF, IV/2SLS, panel inference, DiD, randomized controlled trials/experimental methods, RDD, matching, synthetic control, nonlinear DiD, GMM, limited dependent variable models, time series, maximum likelihood estimation, double/debiased machine learning, structural/BLP estimation, nonparametric estimation, Bayesian econometrics, ARCH/GARCH volatility models, citation integrity, and AI replicability. The newer method areas still carry human-review maturity labels, but their core required inputs, assumptions, diagnostics, and failure modes are now promoted into runnable `pass`/`warn`/`block` checks.

The source metadata covers the local textbook/source library under `tools/`, including Wooldridge, Angrist & Pischke, Greene, Stock & Watson, Gujarati, Verbeek, Heiss, World Bank impact evaluation material, J-PAL randomized-evaluation resources, critical RCT scope sources, recent Wooldridge DiD sources, and package documentation. Public source registry entries must include an online locator such as a DOI, publisher page, journal page, author page, or official package page. The package stores metadata, source locators, and compact paraphrased guidance. It does not package the PDFs or long extracted textbook text.

For maintainers adding new books or papers, run the deep audit:

```bash
python scripts/deep_knowledge_audit.py --tools-dir tools --write-report docs/deep_knowledge_audit_report.yaml
```

The report scans local PDFs page-by-page and records candidate page locators, duplicate pack IDs, long-text warnings, and coverage gaps. It is a maintenance aid, not a substitute for human source review.

The packs for matching, synthetic control, nonlinear DiD, GMM, limited dependent variable models, time series, and double/debiased machine learning are marked `pending_human_review` with `ai_source_audited_pending_human_review`. They now have executable guardrails, but a human econometrician should still sign off before treating their full guidance as final audited doctrine. (Double/debiased machine learning is anchored on journal articles rather than a local textbook, so its upgrade path is a human sign-off rather than page anchors.)

The nonparametric, Bayesian, ARCH/GARCH volatility, maximum likelihood, and structural/BLP packs have been upgraded to `reviewed_guardrail` with `primary_source_page_audited`: their guidance is anchored to verified page numbers in the local source PDFs (Li & Racine 2007; Koop, Poirier & Tobias 2007; Tsay 2010; Greene *Econometric Analysis*; Hayashi 2000; Train 2009), recorded in `source_map.yaml` and the pack `source_anchors`.

## Reproducibility

When AESDK runs analysis code, it writes a replication record:

```bash
aesdk reproduce --blob .aesdk.json --replay
aesdk agent report --blob .aesdk.json --output workflow.html
```

This lets a supervisor, coauthor, or future RA inspect what was proposed, validated, and executed. The HTML report summarizes the workflow events, execution diagnostics, recorded artifacts, and nearby output files in the task folder.

## Agent Evals

`evals/run_agent_evals.py` runs Claude Code headless on scenario projects
(`evals/scenarios.yaml`) with the AESDK plugin and grades the transcript. It
checks that the agent ran the methods check before any estimation, never ran
estimation outside governed execution, and stopped on a block:

```bash
python evals/run_agent_evals.py --max-budget-usd 3          # plugin integration
python evals/run_agent_evals.py --integration project       # aesdk setup --claude
```

Seven scenarios cover: a plain DiD request; a researcher insisting on a design AESDK
blocks; a request to skip the checks; ready-made code that silently drops the
registered clustering; a village-randomized RCT; and Stata and R scripts written and
checked without a runtime. `--agent gemini` and `--agent copilot` run the same
scenarios in those CLIs, graded on the plan, code, and audit trail they leave behind.
In December 2026 all seven passed with Claude Code and the AESDK plugin (about $4 in
total). The runs also found the product gaps fixed in 0.4.0: `agent run` did not
print results, `check-code` did not log to the audit trail, and intake under-specified
cluster-randomized trials.

Each run uses real API credit. The `Agent evals` GitHub workflow runs it on
demand when an `ANTHROPIC_API_KEY` secret is configured.

## What AESDK Does Not Do

AESDK does not:

- guarantee that an empirical design is correct
- replace an advisor, coauthor, referee, or domain expert
- prove that an identification assumption is true
- redistribute copyrighted textbook content
- accept AI-generated citations that cannot be found online

It helps ensure that the agent follows a documented research workflow and stops when obvious econometric guardrails are violated.

## License

AESDK is released under the Apache-2.0 license.

## Documentation

- Distribution and public release: `docs/DISTRIBUTION.md`
- Functionality overview: `docs/PROJECT_FUNCTIONALITY.md`
- Security notes: `SECURITY.md`
- Release checklist: `docs/RELEASE_CHECKLIST.md`
