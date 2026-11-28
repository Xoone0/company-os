"""Run all Company OS offline synthetic & guardrail test suites with Python 3.11+."""
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CRM = ROOT / "projects/P05-company-business-os/modules/cordyscrm-integration"
OTOBO = ROOT / "projects/P07-after-sales-otobo/modules/otobo-adapter"
CONTENT = ROOT / "projects/P08-company-content-operations/modules/content-registry"
SUITES = (
    CRM / "tests",
    CRM / "compatibility/company_maintenance_followup_v0/tests",
    CRM / "compatibility/company_maintenance_offline_compat_v0_1/tests",
    OTOBO / "tests",
    CONTENT / "tests",
    ROOT / "tests",
)


def main():
    with TemporaryDirectory(prefix=".test-sandbox-", dir=ROOT) as temp:
        env = dict(os.environ, TMPDIR=temp, TMP=temp, TEMP=temp)
        for suite in SUITES:
            if not any(suite.glob("test_*.py")):
                raise SystemExit(f"No tests in {suite.relative_to(ROOT)}")
            print(suite.relative_to(ROOT), flush=True)
            subprocess.run(
                [sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", str(suite)],
                cwd=ROOT, env=env, check=True,
            )


if __name__ == "__main__":
    main()
