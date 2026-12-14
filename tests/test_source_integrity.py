import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_tracked_text_sources_have_no_nuls_or_boms_and_are_utf8():
    subprocess.run(
        ["node", "scripts/check-text-sources.mjs"],
        cwd=ROOT,
        check=True,
    )


def test_backend_compiles_without_syntax_errors():
    subprocess.run(
        [sys.executable, "-m", "compileall", "-q", "backend"],
        cwd=ROOT,
        check=True,
    )
