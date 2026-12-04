"""Read the real Codex catalog through TCP, without creating a chat or sending a prompt."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from thechatplace.providers.codex import CodexProvider
from thechatplace.model_details import describe_models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = {"checked": datetime.now(timezone.utc).isoformat(), "operation": "model/list", "prompt_sent": False}
    provider = CodexProvider()
    try:
        models = provider.model_choices()
        descriptions = describe_models("codex", "subscription", models)
        report.update(ok=bool(models), count=len(models), models=[
            {"id": m.model, "label": m.label, "description_present": bool(m.description),
             "efforts": list(m.efforts), "inputs": list(m.input_modalities), "details": d.text}
            for m, d in zip(models, descriptions)])
    except Exception as exc:
        report.update(ok=False, error=type(exc).__name__)
    finally:
        provider.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "models"}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
