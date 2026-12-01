"""Run separate deterministic comparison checks. These are not ASR benchmarks."""
import json
from pathlib import Path
from scoring import align


def evaluate(language):
    cases = json.loads((Path(__file__).parent / "evaluations" / f"{language}.json").read_text(encoding="utf-8"))
    failures = []
    for case in cases:
        actual = align(case["reference"], case["transcript"], language)["counts"]
        if actual != case["counts"]:
            failures.append({"case": case["name"], "expected": case["counts"], "actual": actual})
    return {"language": language, "kind": "text-alignment regression checks, not speech accuracy", "passed": len(cases) - len(failures), "total": len(cases), "failures": failures}


if __name__ == "__main__":
    results = [evaluate(language) for language in ("en", "el")]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(result["failures"] for result in results)))
