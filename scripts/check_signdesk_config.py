"""Report effective SignDesk configuration without printing secrets.

Run from project root: python -m scripts.check_signdesk_config --product PERSONAL_EMPLOYEE
No database connections or provider requests are made.
"""
import argparse
import json
import os
from pathlib import Path
import sys

from dotenv import dotenv_values, load_dotenv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", default="PERSONAL_EMPLOYEE")
    args = parser.parse_args()
    backend = Path(__file__).resolve().parents[1] / "backend"
    env_file = backend / ".env"
    local_values = dotenv_values(env_file)
    overrides = sorted(key for key, value in local_values.items()
                       if (key.upper().startswith("SIGNDESK_") or key.upper() == "ENVIRONMENT")
                       and key in os.environ and os.environ[key] != value)
    load_dotenv(env_file, override=False)  # Match the backend's process-variable precedence.
    sys.path.insert(0, str(backend))
    from app.modules.integration_adapter.public import signdesk_configuration

    status = signdesk_configuration(args.product.strip().upper())
    print(json.dumps({"env_file_exists": env_file.is_file(),
                      "process_overrides": overrides,
                      "configuration": status}, indent=2))
    return 0 if status["start_ready"] or status["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
