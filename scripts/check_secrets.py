import re
import subprocess
import sys
from pathlib import Path

SENSITIVE_SETTING = re.compile(
    r"(?im)^\s*(?P<key>[A-Za-z0-9_.-]*"
    r"(?:service[_-]?role|secret|password|token|private[_-]?key|api[_-]?key|encryption[_-]?key)"
    r"[A-Za-z0-9_.-]*)\s*=\s*(?P<quote>[\"']?)(?P<value>[^\r\n#]*?)(?P=quote)\s*(?:#.*)?$"
)
INLINE_SECRET_VALUE = re.compile(r"\b(?:sb_secret_[A-Za-z0-9_-]{8,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})")
PLACEHOLDERS = {
    "",
    "changeme",
    "change-me",
    "example",
    "replace-me",
    "your-secret",
}


def populated_sensitive_settings(text: str) -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    seen_lines: set[int] = set()
    for match in SENSITIVE_SETTING.finditer(text):
        value = match.group("value").strip().strip("\"'")
        lower_value = value.lower()
        if (
            not value
            or lower_value in PLACEHOLDERS
            or lower_value.startswith("your-")
            or lower_value.startswith("<")
        ):
            continue
        line_no = text.count("\n", 0, match.start()) + 1
        findings.append((line_no, match.group("key")))
        seen_lines.add(line_no)

    for match in INLINE_SECRET_VALUE.finditer(text):
        line_no = text.count("\n", 0, match.start()) + 1
        if line_no not in seen_lines:
            findings.append((line_no, "embedded-secret"))
            seen_lines.add(line_no)
    return sorted(findings)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    paths = {root / ".streamlit" / "secrets.toml"}

    result = subprocess.run(
        ["git", "-C", str(root), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode == 0:
        paths.update(root / name for name in result.stdout.splitlines())

    violations = []
    for path in sorted(paths):
        try:
            relative = path.resolve().relative_to(root)
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        for line, key in populated_sensitive_settings(text):
            violations.append(f"{relative}:{line}: populated sensitive setting '{key}'")

    if violations:
        print("Possible credentials detected; remove them before committing:")
        print("\n".join(violations))
        return 1
    print("No populated sensitive settings found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
