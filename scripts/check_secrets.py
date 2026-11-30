import re
import subprocess
import sys
from pathlib import Path

SENSITIVE_SETTING = re.compile(
    r"(?im)^\s*(?P<key>[A-Za-z0-9_.-]*"
    r"(?:service[_-]?role|secret|password|token|private[_-]?key|api[_-]?key)"
    r"[A-Za-z0-9_.-]*)\s*=\s*(?P<quote>[\"'])"
    r"(?P<value>.*?)(?P=quote)\s*(?:#.*)?$"
)
PLACEHOLDERS = {
    "",
    "changeme",
    "change-me",
    "example",
    "replace-me",
    "your-secret",
}


def populated_sensitive_settings(text: str) -> list[tuple[int, str]]:
    findings = []
    for match in SENSITIVE_SETTING.finditer(text):
        value = match.group("value").strip()
        if value.lower() in PLACEHOLDERS or value.lower().startswith("your-"):
            continue
        findings.append((text.count("\n", 0, match.start()) + 1, match.group("key")))
    return findings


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
