"""Check that analysis code implements the registered plan, and that its output agrees.

Preflight validates what the plan *declares*. Agents that run and revise their
own code make fewer visible errors but a larger share of silent ones: the code
clusters at a different level than registered, drops the declared fixed
effects, regresses a different outcome, or quietly replaces the estimation
library with hand-written matrix algebra. This module closes that gap.

``check_code_conformance`` statically reads Python (statsmodels, pyfixest,
linearmodels), R (fixest, lm/glm + sandwich, estimatr, lfe, plm, did) and Stata
(regress, areg, reghdfe, xtreg, ivregress, ivreg2, logit/probit, csdid, ...)
code, extracts each estimation's outcome, regressors, fixed effects, and
standard-error choice, and compares them with the plan. ``verify_outputs``
reads the run's printed output and Stata log after execution and checks the
reported covariance type, cluster variable, and cluster count.

Static reading is heuristic: it recognizes common estimation idioms and says
so when it finds none, rather than claiming the code is fine.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------


@dataclass
class Estimation:
    language: str
    command: str
    line: int
    outcome: str | None = None
    regressors: str = ""  # raw right-hand side text, for token matching
    fixed_effects: set[str] = field(default_factory=set)
    se_type: str = "unknown"  # cluster | robust | conventional | unknown
    cluster_vars: set[str] = field(default_factory=set)
    sample_filter: str | None = None
    modern_did: bool = False
    text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "command": self.command,
            "line": self.line,
            "outcome": self.outcome,
            "regressors": self.regressors,
            "fixed_effects": sorted(self.fixed_effects),
            "se_type": self.se_type,
            "cluster_vars": sorted(self.cluster_vars),
            "sample_filter": self.sample_filter,
            "modern_did": self.modern_did,
        }


@dataclass
class Finding:
    code: str
    severity: str  # error | warning | info
    message: str
    guidance: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "severity": self.severity, "message": self.message, "guidance": self.guidance}


@dataclass
class ConformanceResult:
    language: str
    estimations: list[Estimation]
    hand_rolled: bool
    findings: list[Finding]
    plan: dict[str, Any]

    @property
    def status(self) -> str:
        severities = {f.severity for f in self.findings}
        if "error" in severities:
            return "block"
        if "warning" in severities:
            return "warn"
        return "pass"

    @property
    def blocked(self) -> bool:
        return self.status == "block"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "language": self.language,
            "plan": self.plan,
            "hand_rolled_estimation": self.hand_rolled,
            "estimations": [e.to_dict() for e in self.estimations],
            "findings": [f.to_dict() for f in self.findings],
        }

    def explain(self) -> str:
        if not self.findings:
            return f"The code matches the plan ({len(self.estimations)} estimation(s) checked)."
        lines = [f"Code-vs-plan check: {self.status}."]
        for item in self.findings:
            lines.append(f"- [{item.severity}] {item.message}")
            if item.guidance:
                lines.append(f"  Fix: {item.guidance}")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Plan facts
# --------------------------------------------------------------------------

_MODERN_DID_ESTIMATORS = {
    "csdid", "callawaysantanna", "callaway_santanna", "cs", "att_gt", "did_imputation", "borusyak",
    "sunab", "sunabraham", "sun_abraham", "did2s", "gardner", "eventstudyinteract", "jwdid", "wooldridge",
    "did_multiplegt", "dcdh", "stackeddid", "stacked", "synthdid",
}


def plan_facts(pap: dict[str, Any], proposal: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect the plan facts the code must honour (proposal overrides PAP)."""

    proposal = proposal or {}
    ident = pap.get("identification", {}) if isinstance(pap.get("identification"), dict) else {}
    data = pap.get("data", {}) if isinstance(pap.get("data"), dict) else {}
    did = pap.get("did_block", {}) if isinstance(pap.get("did_block"), dict) else {}

    def pick(key: str) -> Any:
        value = proposal.get(key)
        return value if value not in (None, "", []) else ident.get(key)

    se_raw = str(pick("standard_errors") or "").lower()
    if re.search(r"(not|no|non|un|without)[ _-]?cluster", se_raw):
        se_type = "robust" if re.search(r"robust|hc", se_raw) else "conventional"
    elif "cluster" in se_raw or "crv" in se_raw or "twoway" in se_raw:
        se_type = "cluster"
    elif re.search(r"robust|hc\d|hetero|white|hac|newey", se_raw):
        se_type = "robust"
    elif re.search(r"conventional|classical|homoskedastic|iid|ols|nonrobust", se_raw):
        se_type = "conventional"
    else:
        se_type = None
    clustering = pick("clustering")
    cluster_vars = [str(v) for v in clustering] if isinstance(clustering, list) else ([str(clustering)] if clustering else [])
    fixed_effects = pick("fixed_effects") or []
    if isinstance(fixed_effects, str):
        fixed_effects = [fixed_effects]
    estimator = str(proposal.get("estimator") or ident.get("strategy") or "")
    return {
        "outcome": pick("outcome_variable"),
        "treatment": pick("treatment_variable"),
        "se_type": se_type,
        "cluster_vars": [v for v in cluster_vars if v.lower() not in {"none", "na", ""}],
        "fixed_effects": [str(v) for v in fixed_effects],
        "estimator": estimator,
        "unit": data.get("unit"),
        "time": data.get("time"),
        "staggered": bool(did.get("staggered_adoption")),
        "modern_estimator_declared": _norm(estimator) in _MODERN_DID_ESTIMATORS
        or _norm(str(proposal.get("did_estimator") or did.get("estimator") or "")) in _MODERN_DID_ESTIMATORS,
    }


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", text.lower())


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _balanced_call_args(text: str, start: int) -> tuple[str, int]:
    """Return the text inside the parentheses that open at ``start``."""

    depth = 0
    quote: str | None = None
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if char == quote and text[index - 1] != "\\":
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index], index
    return text[start + 1 :], len(text)


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    current: list[str] = []
    for index, char in enumerate(text):
        if quote:
            current.append(char)
            if char == quote and (index == 0 or text[index - 1] != "\\"):
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        if char == sep and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return [p.strip() for p in parts]


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _vars_in(text: str) -> set[str]:
    return {token.lower() for token in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", text or "")}


def _parse_formula(formula: str) -> tuple[str | None, str, set[str]]:
    """Split ``y ~ x + z | fe1 + fe2`` into (outcome, rhs, fixed effects)."""

    if "~" not in formula:
        return None, "", set()
    lhs, rhs = formula.split("~", 1)
    outcome_tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", lhs)
    outcome = outcome_tokens[-1] if outcome_tokens else None
    parts = rhs.split("|")
    fixed: set[str] = set()
    if len(parts) > 1:
        fixed |= {v for v in _vars_in(parts[1]) if v not in {"0", "1"}}
    main = parts[0]
    # Factor-variable fixed effects written inline.
    fixed |= {m.lower() for m in re.findall(r"\b(?:C|factor|as\.factor)\(\s*([A-Za-z_][A-Za-z0-9_.]*)", main)}
    return outcome, main, fixed


_HAND_ROLLED = {
    "python": re.compile(r"np\.linalg\.(?:lstsq|inv|pinv|solve)|scipy\.linalg\.(?:lstsq|inv|solve)|\.T\s*@|@\s*\w+\.T\b|linalg\.inv"),
    "r": re.compile(r"solve\s*\(\s*t\s*\(|%\*%\s*solve|crossprod\s*\(|qr\.solve\s*\("),
    "stata": re.compile(r"^\s*(?:mata\b|matrix\s+\w+\s*=\s*(?:inv|invsym|syminv)\s*\()", re.MULTILINE),
}


# --------------------------------------------------------------------------
# Python
# --------------------------------------------------------------------------

_PY_FORMULA_FUNCS = {"ols", "wls", "gls", "glm", "logit", "probit", "poisson", "negativebinomial", "quantreg", "mixedlm"}
_PY_FEOLS_FUNCS = {"feols", "fepois", "feglm"}
_PY_LM_CLASSES = {"PanelOLS", "RandomEffects", "PooledOLS", "BetweenOLS", "FirstDifferenceOLS", "IV2SLS", "IVLIML", "IVGMM"}


def _py_name(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _py_const(node: ast.AST | None) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        return {_py_const(k): _py_const(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, (ast.Attribute, ast.Subscript)):
        # d.state or d["state"] -> "state"
        if isinstance(node, ast.Attribute):
            return node.attr
        sl = node.slice
        return _py_const(sl)
    if isinstance(node, ast.Name):
        return node.id
    return None


def _py_kw(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _python_estimations(code: str, plan: dict[str, Any]) -> list[Estimation]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    models: dict[str, Estimation] = {}
    estimations: list[Estimation] = []

    def from_model_call(call: ast.Call) -> Estimation | None:
        func = _py_name(call.func)
        formula = _py_const(call.args[0]) if call.args else _py_const(_py_kw(call, "formula"))
        if func in _PY_FORMULA_FUNCS or func == "from_formula":
            if not isinstance(formula, str):
                return None
            outcome, rhs, fixed = _parse_formula(formula)
            owner = _py_name(call.func.value) if isinstance(call.func, ast.Attribute) else ""
            est = Estimation("python", f"{owner}.{func}".strip("."), call.lineno, outcome, rhs, fixed)
            if owner in _PY_LM_CLASSES:
                if "entityeffects" in _vars_in(rhs) and plan.get("unit"):
                    est.fixed_effects.add(str(plan["unit"]).lower())
                if "timeeffects" in _vars_in(rhs) and plan.get("time"):
                    est.fixed_effects.add(str(plan["time"]).lower())
            est.se_type = "conventional"
            return est
        if func in _PY_FEOLS_FUNCS and isinstance(formula, str):
            outcome, rhs, fixed = _parse_formula(formula)
            est = Estimation("python", f"pyfixest.{func}", call.lineno, outcome, rhs, fixed)
            vcov = _py_const(_py_kw(call, "vcov"))
            if isinstance(vcov, dict) and vcov:
                kind, var = next(iter(vcov.items()))
                if str(kind).upper().startswith("CRV"):
                    est.se_type = "cluster"
                    est.cluster_vars |= _vars_in(str(var).replace("+", " "))
            elif isinstance(vcov, str):
                est.se_type = "robust" if vcov.lower() in {"hetero", "hc1", "hc2", "hc3"} else "conventional"
            elif fixed and "|" in formula:  # pyfixest, like fixest, clusters by the first fixed effect
                tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", formula.split("|")[1])
                est.se_type = "cluster"
                est.cluster_vars |= {tokens[0].lower()} if tokens else set()
            else:
                est.se_type = "conventional"
            return est
        return None

    def apply_fit(est: Estimation, fit: ast.Call) -> None:
        cov = _py_const(_py_kw(fit, "cov_type"))
        if not cov:
            est.se_type = "conventional"
            return
        cov = str(cov).lower()
        if cov.startswith("cluster"):
            est.se_type = "cluster"
            kwds = _py_const(_py_kw(fit, "cov_kwds"))
            if isinstance(kwds, dict) and kwds.get("groups") is not None:
                est.cluster_vars.add(str(kwds["groups"]).lower())
            for flag, fact in (("cluster_entity", "unit"), ("cluster_time", "time")):
                if _py_const(_py_kw(fit, flag)) is True and plan.get(fact):
                    est.cluster_vars.add(str(plan[fact]).lower())
            clusters = _py_kw(fit, "clusters")
            if clusters is not None:
                est.cluster_vars.add(str(_py_const(clusters)).lower())
        elif cov in {"hc0", "hc1", "hc2", "hc3", "robust", "hac", "heteroskedastic", "kernel"}:
            est.se_type = "robust"
        else:
            est.se_type = "conventional"

    seen: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            est = from_model_call(node.value)
            if est is not None:
                seen.add(id(node.value))
                est.text = ast.get_source_segment(code, node.value) or ""
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        models[target.id] = est
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _py_name(node.func) == "fit" and isinstance(node.func, ast.Attribute):
            inner = node.func.value
            est = None
            if isinstance(inner, ast.Call):
                est = from_model_call(inner)
                if est is not None:
                    seen.add(id(inner))
            elif isinstance(inner, ast.Name) and inner.id in models:
                est = models[inner.id]
            if est is not None:
                apply_fit(est, node)
                est.text = ast.get_source_segment(code, node) or ""
                if est not in estimations:
                    estimations.append(est)
        elif _py_name(node.func) in _PY_FEOLS_FUNCS and id(node) not in seen:
            est = from_model_call(node)
            if est is not None:
                est.text = ast.get_source_segment(code, node) or ""
                estimations.append(est)
    for est in models.values():
        if est not in estimations:
            estimations.append(est)
    for est in estimations:
        est.modern_did = bool(re.search(r"\b(?:csdid|ATTgt|did_imputation|differences\.ATTgt)\b", code))
    if re.search(r"\b(?:differences|csdid)\b", code) and not estimations:
        estimations.append(Estimation("python", "modern-did", 1, modern_did=True))
    return estimations


# --------------------------------------------------------------------------
# R
# --------------------------------------------------------------------------

_R_CALLS = ("feols", "feglm", "fepois", "lm", "glm", "lm_robust", "iv_robust", "felm", "plm", "ivreg", "att_gt", "did_imputation", "did2s")


def _r_arg(args: list[str], name: str) -> str | None:
    for arg in args:
        match = re.match(rf"^{re.escape(name)}\s*=\s*(.+)$", arg, flags=re.DOTALL)
        if match:
            return match.group(1).strip()
    return None


def _r_strip(value: str | None) -> str:
    return (value or "").strip().strip("\"'").lstrip("~").strip()


def _r_estimations(code: str, plan: dict[str, Any]) -> list[Estimation]:
    clean = "\n".join(line.split("#", 1)[0] for line in code.splitlines())
    estimations: list[Estimation] = []
    pattern = re.compile(r"(?<![\w.])(" + "|".join(_R_CALLS) + r")\s*\(")
    for match in pattern.finditer(clean):
        name = match.group(1)
        inner, _ = _balanced_call_args(clean, match.end() - 1)
        args = _split_top_level(inner)
        formula = next((a for a in args if "~" in a and "=" not in a.split("~")[0]), _r_arg(args, "formula") or "")
        line = _line_of(clean, match.start())
        est = Estimation("r", name, line, text=f"{name}({inner})")
        if name in {"att_gt", "did_imputation", "did2s"}:
            est.modern_did = True
            est.outcome = _r_strip(_r_arg(args, "yname")) or None
            est.regressors = inner
            clusters = _r_arg(args, "clustervars") or _r_arg(args, "cluster_var")
            est.se_type = "cluster"
            est.cluster_vars |= _vars_in(_r_strip(clusters)) or ({str(plan.get("unit")).lower()} if plan.get("unit") else set())
            estimations.append(est)
            continue
        outcome, rhs, fixed = _parse_formula(formula)
        est.outcome, est.regressors, est.fixed_effects = outcome, rhs, fixed
        if name == "felm":
            parts = formula.split("|")
            est.fixed_effects = _vars_in(parts[1]) - {"0"} if len(parts) > 1 else set()
            if len(parts) > 3 and _vars_in(parts[3]) - {"0"}:
                est.se_type, est.cluster_vars = "cluster", _vars_in(parts[3]) - {"0"}
            else:
                est.se_type = "conventional"
        elif name in {"feols", "feglm", "fepois"}:
            cluster = _r_arg(args, "cluster") or _r_arg(args, "vcov")
            se = _r_strip(_r_arg(args, "se"))
            if cluster and "~" in cluster or (cluster and _r_strip(cluster) not in {"iid", "hetero", "hc1", "standard", "cluster", "twoway"}):
                est.se_type, est.cluster_vars = "cluster", _vars_in(_r_strip(cluster).replace("+", " "))
            elif _r_strip(cluster) in {"hetero", "hc1"} or se in {"hetero", "hc1"}:
                est.se_type = "robust"
            elif _r_strip(cluster) in {"iid", "standard"} or se in {"iid", "standard"}:
                est.se_type = "conventional"
            elif fixed:  # fixest default: cluster by the first fixed effect
                first = formula.split("|")[1] if "|" in formula else ""
                tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", first)
                est.se_type, est.cluster_vars = "cluster", {tokens[0].lower()} if tokens else set()
            else:
                est.se_type = "conventional"
        elif name in {"lm_robust", "iv_robust"}:
            clusters = _r_arg(args, "clusters")
            if clusters:
                est.se_type, est.cluster_vars = "cluster", _vars_in(_r_strip(clusters))
            else:
                est.se_type = "robust"
        else:  # lm, glm, plm, ivreg: conventional unless a sandwich covariance is applied later
            est.se_type = "conventional"
            if name == "plm" and re.search(r"model\s*=\s*['\"]within['\"]", inner) and plan.get("unit"):
                est.fixed_effects.add(str(plan["unit"]).lower())
            cl = re.search(r"vcovCL\s*\([^)]*cluster\s*=\s*~?\s*([A-Za-z_][\w.+ ]*)", clean)
            if cl:
                est.se_type, est.cluster_vars = "cluster", _vars_in(cl.group(1).replace("+", " "))
            elif re.search(r"vcovHC\s*\([^)]*cluster\s*=\s*['\"](group|time)['\"]", clean):
                kind = re.search(r"cluster\s*=\s*['\"](group|time)['\"]", clean).group(1)
                fact = plan.get("unit") if kind == "group" else plan.get("time")
                est.se_type, est.cluster_vars = "cluster", {str(fact).lower()} if fact else set()
            elif re.search(r"vcovHC\s*\(|coeftest\s*\([^)]*vcov", clean):
                est.se_type = "robust"
        subset = _r_arg(args, "subset")
        if subset:
            est.sample_filter = subset
        estimations.append(est)
    if re.search(r"\bsunab\s*\(", clean):
        for est in estimations:
            est.modern_did = True
    return estimations


# --------------------------------------------------------------------------
# Stata
# --------------------------------------------------------------------------

_STATA_COMMANDS = {
    "regress": "regress", "reg": "regress", "regr": "regress", "regre": "regress", "regres": "regress",
    "areg": "areg", "reghdfe": "reghdfe", "xtreg": "xtreg", "ivregress": "ivregress", "ivreg2": "ivreg2",
    "ivreghdfe": "ivreghdfe", "xtivreg": "xtivreg", "logit": "logit", "logistic": "logit", "probit": "probit",
    "ologit": "ologit", "oprobit": "oprobit", "poisson": "poisson", "nbreg": "nbreg", "ppmlhdfe": "ppmlhdfe",
    "tobit": "tobit", "csdid": "csdid", "did_imputation": "did_imputation", "jwdid": "jwdid",
    "eventstudyinteract": "eventstudyinteract", "did_multiplegt": "did_multiplegt", "didregress": "didregress",
    "xtdidregress": "xtdidregress", "rdrobust": "rdrobust", "newey": "newey",
}
_STATA_MODERN = {"csdid", "did_imputation", "jwdid", "eventstudyinteract", "did_multiplegt"}
_STATA_PREFIX = re.compile(r"^(?:(?:quietly|qui|noisily|noi|capture|cap|xi|eststo|est\s+sto\s+\w+|bootstrap[^:]*|by[^:]*|bysort[^:]*|svy[^:]*)\s*:?\s*)+", re.IGNORECASE)


def _stata_lines(code: str) -> list[tuple[int, str]]:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), code, flags=re.DOTALL)
    out: list[tuple[int, str]] = []
    buffer, start = "", 0
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("//", 1)[0].rstrip() if "///" not in raw else raw
        if not buffer and line.lstrip().startswith("*"):
            continue
        if line.rstrip().endswith("///"):
            if not buffer:
                start = number
            buffer += line.rstrip()[:-3] + " "
            continue
        if buffer:
            out.append((start, buffer + line.split("//", 1)[0]))
            buffer = ""
        else:
            out.append((number, line))
    return out


def _stata_option(options: str, *names: str) -> str | None:
    for name in names:
        match = re.search(rf"(?<![\w]){name}\s*\(", options, flags=re.IGNORECASE)
        if match:
            inner, _ = _balanced_call_args(options, match.end() - 1)
            return inner
    return None


def _stata_estimations(code: str, plan: dict[str, Any]) -> list[Estimation]:
    estimations: list[Estimation] = []
    xtset_unit = None
    for _, line in _stata_lines(code):
        m = re.match(r"^\s*(?:xtset|tsset)\s+(\w+)", line, flags=re.IGNORECASE)
        if m:
            xtset_unit = m.group(1).lower()
    for number, line in _stata_lines(code):
        body = _STATA_PREFIX.sub("", line.strip())
        match = re.match(r"^([A-Za-z_][\w]*)\b(.*)$", body)
        if not match or match.group(1).lower() not in _STATA_COMMANDS:
            continue
        command = _STATA_COMMANDS[match.group(1).lower()]
        rest = match.group(2)
        cut = _top_level_comma(rest)
        main, options = rest[:cut], rest[cut + 1 :]
        sample = None
        sm = re.search(r"\b(if|in)\b(.*)$", main)
        if sm:
            sample = sm.group(0).strip()
            main = main[: sm.start()]
        main = re.sub(r"\[[^\]]*\]", " ", main)  # weights
        if command == "ivregress":
            main = re.sub(r"^\s*(2sls|liml|gmm)\b", "", main)
        tokens = re.findall(r"[A-Za-z_][\w.#]*", re.sub(r"\(([^)]*)\)", r" \1 ", main))
        est = Estimation("stata", command, number, text=body, sample_filter=sample)
        est.outcome = tokens[0].split(".")[-1] if tokens else None
        est.regressors = " ".join(tokens[1:]) + " " + main
        est.modern_did = command in _STATA_MODERN
        absorb = _stata_option(options, "absorb", "a")
        if absorb:
            est.fixed_effects |= {t.split(".")[-1].lower() for t in re.findall(r"[A-Za-z_][\w.#]*", absorb) if "#" not in t}
        est.fixed_effects |= {t.split(".", 1)[1].lower() for t in tokens[1:] if t.lower().startswith("i.") and "#" not in t}
        if command == "xtreg" and re.search(r"(?<!\w)fe(?!\w)", options) and xtset_unit:
            est.fixed_effects.add(xtset_unit)
        vce = _stata_option(options, "vce")
        cluster = _stata_option(options, "cluster", "cl")
        if vce and re.match(r"^\s*cl(?:uster)?\b", vce, flags=re.IGNORECASE):
            est.se_type, est.cluster_vars = "cluster", {v.lower() for v in vce.split()[1:]}
        elif cluster:
            est.se_type, est.cluster_vars = "cluster", {v.lower() for v in cluster.split()}
        elif (vce and re.match(r"^\s*(r|robust|hc\d)\b", vce, flags=re.IGNORECASE)) or re.search(r"(?<![\w(])(r|robust)(?![\w)])", options):
            est.se_type = "robust"
        elif command == "csdid":
            est.se_type = "cluster"
            ivar = _stata_option(options, "ivar")
            est.cluster_vars = {ivar.strip().lower()} if ivar else set()
        elif command == "newey":
            est.se_type = "robust"
        else:
            est.se_type = "conventional"
        estimations.append(est)
    return estimations


def _top_level_comma(text: str) -> int:
    depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            return index
    return len(text)


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------


def _mentions(text: str, name: str | None) -> bool:
    if not name:
        return False
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(name.lower())}(?![A-Za-z0-9_])", (text or "").lower()))


def extract_estimations(code: str, language: str, plan: dict[str, Any] | None = None) -> list[Estimation]:
    plan = plan or {}
    language = language.lower()
    if language == "python":
        return _python_estimations(code, plan)
    if language == "r":
        return _r_estimations(code, plan)
    if language == "stata":
        return _stata_estimations(code, plan)
    return []


def check_code_conformance(
    code: str,
    language: str,
    pap: dict[str, Any],
    proposal: dict[str, Any] | None = None,
) -> ConformanceResult:
    """Compare the estimations in ``code`` with the registered plan."""

    plan = plan_facts(pap, proposal)
    language = language.lower()
    estimations = extract_estimations(code, language, plan)
    hand_rolled = bool(_HAND_ROLLED.get(language, re.compile(r"$^")).search(code))
    findings: list[Finding] = []

    if not estimations:
        if hand_rolled:
            findings.append(
                Finding(
                    "CODE-EST-002",
                    "error" if plan["se_type"] == "cluster" else "warning",
                    "The code computes estimates with hand-written matrix algebra instead of an estimation command.",
                    "Use the standard estimation command for the registered design (for example reghdfe/feols/statsmodels) "
                    "so standard errors and clustering are computed correctly and can be verified. If a library fails to "
                    "load inside AESDK, raise AESDK_SANDBOX_MEM_MB rather than rewriting the estimator.",
                )
            )
        else:
            findings.append(
                Finding(
                    "CODE-NONE-001",
                    "info",
                    "AESDK did not recognize an estimation command in this code, so it cannot confirm the code matches the plan.",
                    "Check by hand that the code estimates the registered outcome, treatment, fixed effects, and standard errors.",
                )
            )
        return ConformanceResult(language, estimations, hand_rolled, findings, plan)

    if hand_rolled:
        findings.append(
            Finding(
                "CODE-EST-003",
                "warning",
                "Besides estimation commands, the code also does hand-written matrix algebra; make sure no reported estimate or standard error comes from it.",
            )
        )

    outcome, treatment = plan["outcome"], plan["treatment"]
    main = [
        e for e in estimations
        if (not outcome or (e.outcome or "").lower() == str(outcome).lower() or _mentions(e.outcome or "", outcome))
        and (not treatment or e.modern_did or _mentions(e.regressors, treatment) or _mentions(e.text, treatment))
    ]
    if outcome and not any((e.outcome or "").lower() == str(outcome).lower() or _mentions(e.outcome or "", outcome) for e in estimations):
        found = ", ".join(sorted({e.outcome for e in estimations if e.outcome})) or "none"
        findings.append(
            Finding(
                "CODE-OUTCOME-001",
                "error",
                f"No estimation uses the registered outcome '{outcome}' (the code estimates: {found}).",
                "Estimate the registered outcome, or update the plan and re-run the methods check if the outcome changed.",
            )
        )
    elif treatment and not main:
        findings.append(
            Finding(
                "CODE-TREAT-001",
                "error",
                f"No estimation of '{outcome}' includes the registered treatment '{treatment}'.",
                "Include the registered treatment variable (or its interaction) in the main specification.",
            )
        )
    checked = main or estimations

    if plan["se_type"] == "cluster":
        declared = {v.lower() for v in plan["cluster_vars"]}
        for est in checked:
            if est.se_type in {"conventional", "robust"}:
                findings.append(
                    Finding(
                        "CODE-SE-001",
                        "error",
                        f"Line {est.line} ({est.command}) uses {est.se_type} standard errors, but the plan registers standard errors "
                        f"clustered by {', '.join(plan['cluster_vars']) or 'the declared level'}.",
                        _cluster_fix(est.language, plan["cluster_vars"]),
                    )
                )
            elif est.se_type == "cluster" and declared and est.cluster_vars and not (est.cluster_vars & declared):
                findings.append(
                    Finding(
                        "CODE-SE-002",
                        "error",
                        f"Line {est.line} ({est.command}) clusters by {', '.join(sorted(est.cluster_vars))}, but the plan registers "
                        f"clustering by {', '.join(plan['cluster_vars'])}.",
                        _cluster_fix(est.language, plan["cluster_vars"]),
                    )
                )
            elif est.se_type == "cluster" and declared and len(declared) > 1 and not declared <= est.cluster_vars:
                findings.append(
                    Finding(
                        "CODE-SE-004",
                        "error",
                        f"Line {est.line} ({est.command}) clusters by {', '.join(sorted(est.cluster_vars))}; the plan registers multiway "
                        f"clustering by {', '.join(plan['cluster_vars'])}.",
                    )
                )
    elif plan["se_type"] == "robust":
        for est in checked:
            if est.se_type == "conventional":
                findings.append(
                    Finding(
                        "CODE-SE-003",
                        "warning",
                        f"Line {est.line} ({est.command}) uses conventional standard errors; the plan registers robust standard errors.",
                    )
                )

    for fe in plan["fixed_effects"]:
        fe_l = fe.lower()
        for est in checked:
            if est.modern_did:
                continue
            if fe_l not in est.fixed_effects and not _mentions(est.regressors, f"i.{fe_l}") and not _mentions(est.regressors, fe_l):
                findings.append(
                    Finding(
                        "CODE-FE-001",
                        "warning",
                        f"Line {est.line} ({est.command}) does not include the registered '{fe}' fixed effects.",
                        f"Absorb or include '{fe}' fixed effects as registered, or update the plan.",
                    )
                )

    if (plan["staggered"] or plan["modern_estimator_declared"]) and not any(e.modern_did for e in estimations):
        findings.append(
            Finding(
                "CODE-DID-001",
                "error" if plan["modern_estimator_declared"] else "warning",
                "The plan registers staggered adoption or a heterogeneity-robust DiD estimator, but the code only runs "
                "standard two-way fixed effects regressions.",
                "Use the registered estimator (for example csdid/did_imputation in Stata, did::att_gt or fixest::sunab in R).",
            )
        )

    for est in checked:
        if est.sample_filter:
            findings.append(
                Finding(
                    "CODE-SAMPLE-001",
                    "info",
                    f"Line {est.line} ({est.command}) restricts the sample ({est.sample_filter.strip()[:80]}); confirm the restriction is in the plan.",
                )
            )
    return ConformanceResult(language, estimations, hand_rolled, _dedupe(findings), plan)


def _dedupe(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, str]] = set()
    out = []
    for item in findings:
        key = (item.code, item.message)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _cluster_fix(language: str, cluster_vars: list[str]) -> str:
    var = " ".join(cluster_vars) or "<cluster variable>"
    return {
        "stata": f"Add `vce(cluster {var})` to the estimation command.",
        "r": f"Use `cluster = ~{' + '.join(cluster_vars) or var}` in fixest (or vcovCL with that cluster).",
        "python": f"Use `.fit(cov_type='cluster', cov_kwds={{'groups': df['{cluster_vars[0] if cluster_vars else var}']}})` "
        f"(statsmodels) or `vcov={{'CRV1': '{'+'.join(cluster_vars) or var}'}}` (pyfixest).",
    }.get(language, f"Cluster standard errors by {var}.")


# --------------------------------------------------------------------------
# Output verification
# --------------------------------------------------------------------------

_OUTPUT_PATTERNS = {
    "stata_clusters": re.compile(r"Std\.\s*[Ee]rr\.\s*adjusted\s+for\s+([\d,]+)\s+clusters\s+in\s+([A-Za-z_]\w*)"),
    "stata_robust": re.compile(r"^\s*\|?\s*Robust\s*$|\bRobust\s+(?:Std\.\s*[Ee]rr|std\.\s*err)", re.MULTILINE),
    "stata_nobs": re.compile(r"Number of obs\s*=\s*([\d,]+)"),
    "statsmodels_cov": re.compile(r"Covariance Type:\s+(\S+)"),
    "statsmodels_nobs": re.compile(r"No\. Observations:\s+([\d,]+)"),
    "fixest_se": re.compile(r"Standard-errors:\s*([^\n]+)"),
    "fixest_nobs": re.compile(r"(?<!No\. )\bObservations:\s*([\d,]+)"),
    "pyfixest_inference": re.compile(r"Inference:\s*([^\n]+)"),
}


def verify_outputs(text: str, pap: dict[str, Any], proposal: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read printed output / logs and compare reported inference with the plan."""

    plan = plan_facts(pap, proposal)
    facts: dict[str, Any] = {"cluster_counts": [], "cluster_vars": [], "covariance_types": [], "nobs": []}
    for count, var in _OUTPUT_PATTERNS["stata_clusters"].findall(text or ""):
        facts["cluster_counts"].append(int(count.replace(",", "")))
        facts["cluster_vars"].append(var.lower())
        facts["covariance_types"].append("cluster")
    if _OUTPUT_PATTERNS["stata_robust"].search(text or "") and not facts["cluster_counts"]:
        facts["covariance_types"].append("robust")
    for cov in _OUTPUT_PATTERNS["statsmodels_cov"].findall(text or ""):
        facts["covariance_types"].append("cluster" if cov.lower().startswith("cluster") else ("conventional" if cov == "nonrobust" else "robust"))
    for se in _OUTPUT_PATTERNS["fixest_se"].findall(text or ""):
        m = re.search(r"Clustered\s*\(([^)]*)\)", se)
        if m:
            facts["covariance_types"].append("cluster")
            facts["cluster_vars"].extend(_vars_in(m.group(1)))
        else:
            facts["covariance_types"].append("robust" if re.search(r"Heterosk|White|HC", se) else "conventional")
    for inf in _OUTPUT_PATTERNS["pyfixest_inference"].findall(text or ""):
        facts["covariance_types"].append("cluster" if "CRV" in inf.upper() else ("robust" if "HC" in inf.upper() or "hetero" in inf.lower() else "conventional"))
    for key in ("stata_nobs", "statsmodels_nobs", "fixest_nobs"):
        facts["nobs"].extend(int(n.replace(",", "")) for n in _OUTPUT_PATTERNS[key].findall(text or ""))

    findings: list[Finding] = []
    if not facts["covariance_types"]:
        findings.append(
            Finding(
                "OUT-NONE-001",
                "info",
                "The run's output did not include a recognizable regression table, so AESDK could not confirm the reported "
                "standard errors. Print the full estimation output (or the Stata log) to enable this check.",
            )
        )
    elif plan["se_type"] == "cluster":
        if any(kind != "cluster" for kind in facts["covariance_types"]):
            findings.append(
                Finding(
                    "OUT-SE-001",
                    "error",
                    "The printed results include non-clustered standard errors, but the plan registers clustered standard errors.",
                    "Re-run with the registered clustering before reporting these results.",
                )
            )
        declared = {v.lower() for v in plan["cluster_vars"]}
        reported = set(facts["cluster_vars"])
        if declared and reported and not reported <= declared and not (reported & declared):
            findings.append(
                Finding(
                    "OUT-SE-002",
                    "error",
                    f"The output reports clustering by {', '.join(sorted(reported))}; the plan registers {', '.join(sorted(declared))}.",
                )
            )
    if facts["cluster_counts"] and min(facts["cluster_counts"]) < 42:
        findings.append(
            Finding(
                "OUT-CLUST-001",
                "warning",
                f"Standard errors use only {min(facts['cluster_counts'])} clusters; cluster-robust inference can over-reject with "
                "fewer than about 40-50 clusters.",
                "Report wild-cluster-bootstrap p-values (boottest in Stata, fwildclusterboot in R) alongside the main results.",
            )
        )
    severities = {f.severity for f in findings}
    status = "fail" if "error" in severities else ("warn" if "warning" in severities else "pass")
    return {"status": status, "facts": facts, "findings": [f.to_dict() for f in findings]}


def check_code(
    *,
    pap_path: str | Path,
    code_path: str | Path,
    proposal: dict[str, Any] | str | Path | None = None,
    language: str | None = None,
    output_path: str | Path | None = None,
    blob_path: str | Path | None = None,
) -> dict[str, Any]:
    """File-based entry point: check code (and optionally a log/output file) against the plan.

    The result is also logged in the project's ``.aesdk.json`` (``blob_path``, or
    the one next to the PAP when it exists), so the audit trail shows mismatches
    that were caught and fixed before the governed run.
    """

    import json

    import yaml

    from aesdk.sandbox.runner import infer_language_from_path, normalize_language

    pap = yaml.safe_load(Path(pap_path).read_text(encoding="utf-8-sig")) or {}
    if isinstance(proposal, (str, Path)):
        proposal_dict = json.loads(Path(proposal).read_text(encoding="utf-8-sig"))
    else:
        proposal_dict = proposal or {}
    active_language = normalize_language(language) if language else infer_language_from_path(code_path)
    code_text = Path(code_path).read_text(encoding="utf-8-sig", errors="replace")
    result = check_code_conformance(code_text, active_language, pap, proposal_dict)
    report = {"code": result.to_dict(), "explanation": result.explain()}
    if output_path:
        report["output"] = verify_outputs(
            Path(output_path).read_text(encoding="utf-8", errors="replace"), pap, proposal_dict
        )
    blob = Path(blob_path) if blob_path else Path(pap_path).parent / ".aesdk.json"
    if blob.exists():
        try:
            from aesdk.trace.blob import ReplicationBlob

            record = ReplicationBlob.load(blob)
            record.record("code_conformance", {**result.to_dict(), "code_path": str(code_path), "source": "check-code"})
            record.save(blob)
            report["logged_to"] = str(blob)
        except Exception as exc:  # never fail the check because the audit file is unreadable
            report["log_error"] = f"Could not log the check in {blob}: {exc}"
    return report
