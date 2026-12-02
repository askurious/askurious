"""Only known files lie at the top of the repository: a file that got there by a slip of a command (66 of them on
2026-11-29, named after lines of code) is refused, as a new one is until it is named here."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
KNOWN = {".dockerignore", ".gitattributes", ".gitignore", "CITATION.cff", "CLAUDE.md", "CODE_OF_CONDUCT.md",
         "CONTRIBUTING.md", "LICENSE", "LICENSE.de.txt", "NOTICE", "README.md", "SECURITY.md", "config.py",
         "licence.md", "log.md", "requirements-dev.txt", "requirements-postgres.txt",
         "requirements.lock", "requirements.txt", "ruff.toml", "run.py", "wsgi.py"}


def test_only_known_files_at_the_top_of_the_repository():
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout
    top = {name for name in tracked.decode("utf-8").split("\0") if name and "/" not in name}
    assert top - KNOWN == set()
