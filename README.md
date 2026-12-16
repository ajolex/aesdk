# AESDK

Econometrics guardrails for AI coding agents.

AI agents write analysis code fast, and they can pick the wrong estimator, skip
diagnostics, or use the wrong standard errors. AESDK checks the analysis plan
**before** code runs: **pass**, **warn**, or **block**. It also keeps an audit
trail.

It covers OLS, IV, panel FE, DiD, RCTs, RDD, matching, synthetic control, GMM,
limited dependent variables, time series, MLE, DML, structural, nonparametric,
Bayesian, and GARCH, in Python, R, and Stata.

## Install

```bash
pip install "aesdk[mcp]"
aesdk setup
```

That's it. Then describe your analysis to your AI assistant in plain language.

## Use it with

| Tool | How |
|---|---|
| Claude Code | `/plugin install aesdk --marketplace ajolex/aesdk` (or `aesdk setup --claude`). Hooks block analysis code that skips the check. |
| Claude Desktop | `aesdk connect-claude`, or `aesdk mcpb` and double-click the file. |
| Gemini CLI | `aesdk setup --gemini`. Same hooks as Claude Code. |
| GitHub Copilot CLI / cloud agent | `aesdk setup --copilot`. Same hooks. |
| Codex, other agents | `aesdk setup --skills` writes `AGENTS.md` and Agent Skills. |
| ChatGPT / Claude chat | `aesdk chat-guide --target chatgpt` (or `claude`) and paste it in. |

## What the agent runs

```bash
aesdk agent intake --prompt "Estimate the policy effect with DiD" --method did --output-dir .
aesdk agent preflight --method did --pap pap.yaml --proposal proposal.json
aesdk agent check-code --pap pap.yaml --proposal proposal.json --code-file analysis.py
aesdk agent run --method did --pap pap.yaml --proposal proposal.json --code-file analysis.py
aesdk agent package --pap pap.yaml --proposal proposal.json
```

A block stops the analysis. A warning needs your OK. `check-code` catches code that
quietly does something other than the plan (wrong clustering, missing fixed effects,
a different outcome). `package` writes the README's AI Use Statement for journals and
funders.

## Try it

```bash
python docs/examples/simulated_did_training_policy/generate_data.py
aesdk agent preflight --method did \
  --pap docs/examples/simulated_did_training_policy/pap.yaml \
  --proposal docs/examples/simulated_did_training_policy/proposal_blocked.json
```

This proposal is blocked: panel DiD without clustered standard errors.

## What it doesn't do

It does not prove your design is right. It checks that the workflow follows
documented econometric guardrails and stops on clear violations.

## More

- [Full guide](docs/GUIDE.md): Python API, Stata/R, code-vs-plan check, replication packages, AI Replicability Passport, data-aware checks, MCP, evals
- [Tell us how you use AESDK](https://github.com/ajolex/aesdk/issues/new?template=how-i-use-aesdk.md)
- [How it works](docs/PROJECT_FUNCTIONALITY.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · Apache-2.0
