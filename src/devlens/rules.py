"""What every rule means, in words: the names shown in the HTML report and in SARIF viewers."""

from __future__ import annotations

from dataclasses import dataclass

DOCS = "https://github.com/JoaoAlves20/DevLens/blob/main/docs/report-format.md#rules"


@dataclass(frozen=True)
class Rule:
    title: str
    help: str


RULES: dict[str, Rule] = {
    "architecture.cycle": Rule(
        "Import cycle",
        "These files import each other in a circle, so none can be understood, tested or "
        "changed alone. Move what they share to a file that imports none of them.",
    ),
    "architecture.god-module": Rule(
        "God module",
        "Many files depend on this one, and it depends on many others: a change in either "
        "side reaches the rest. Split it by responsibility.",
    ),
    "architecture.layer-violation": Rule(
        "Layer violation",
        "A file imports a layer above its own. Move the code down, or pass what it needs from "
        "the layer above.",
    ),
    "code.complex-function": Rule(
        "Complex function",
        "The function has many paths, each one a case to understand and to test. Extract parts "
        "of it into functions with a name.",
    ),
    "config.invalid": Rule(
        "Invalid devlens.toml",
        "The configuration file could not be used, so the defaults were.",
    ),
    "deps.outdated": Rule(
        "Outdated dependencies",
        "Direct dependencies are at least one major version behind the latest release.",
    ),
    "deps.unread-lockfile": Rule(
        "Lockfile not read",
        "The lockfile is invalid or too large, so its packages were not checked.",
    ),
    "deps.vulnerable": Rule(
        "Vulnerable dependency",
        "The exact version in use has known vulnerabilities. Update it to the fixed version.",
    ),
    "duplication.clone": Rule(
        "Duplicated code",
        "The same code is in more than one place: a fix in one copy is easily forgotten in the "
        "others.",
    ),
    "history.hotspot": Rule(
        "Hotspot",
        "The file changes often and is complex: simplifying it pays off more than elsewhere.",
    ),
    "rails.complex-action": Rule(
        "Complex controller method",
        "A controller should only connect the request to the domain. Move the logic to a model "
        "or a service.",
    ),
    "rails.eol-version": Rule(
        "Rails version out of support",
        "This Rails version no longer gets every fix. Plan the upgrade.",
    ),
    "rails.fat-controller": Rule(
        "Fat controller",
        "The controller has many lines or methods. Split it by resource, or move logic out.",
    ),
    "rails.fat-model": Rule(
        "Fat model",
        "The model has many lines or methods. Extract concepts of the domain from it.",
    ),
    "stack.invalid-manifest": Rule(
        "Invalid manifest",
        "The manifest could not be read, so its dependencies are unknown.",
    ),
    "structure.large-file": Rule(
        "Large file",
        "The file has many lines of code. Split it by responsibility.",
    ),
    "structure.missing-changelog": Rule(
        "No changelog", "A changelog tells users what changed in each version."
    ),
    "structure.missing-ci": Rule(
        "No continuous integration", "Without CI, nothing checks each change automatically."
    ),
    "structure.missing-contributing": Rule(
        "No contributing guide", "A contributing guide tells people how to propose changes."
    ),
    "structure.missing-docs": Rule(
        "No documentation folder", "There is no documentation besides the README."
    ),
    "structure.missing-license": Rule(
        "No license", "Without a license nobody else may legally use the code."
    ),
    "structure.missing-lockfile": Rule(
        "No lockfile", "Without a lockfile, two installs can get different versions."
    ),
    "structure.missing-readme": Rule("No README", "Nothing says what the project is."),
    "structure.missing-tests": Rule("No tests", "No test file or folder was found."),
}


def rule(rule_id: str) -> Rule:
    """The rule, or its id as the title when a newer report has rules unknown here."""
    return RULES.get(rule_id) or Rule(rule_id, "")
