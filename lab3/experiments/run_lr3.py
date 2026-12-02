"""Відтворення прогонів ЛР3: R0/T0/T1, мутації M1–M3, виправлення, Bandit.

Запуск із теки lab3/ (потрібен Git і залежності з requirements-lock.txt):

    python experiments/run_lr3.py baseline   # крок 1 і підсумкова таблиця: T0/T1 на R0
    python experiments/run_lr3.py control    # крок 4: контрольні запити до M1–M3
    python experiments/run_lr3.py matrix     # крок 5: T0/T1 (і T0+AI) на M1–M3
    python experiments/run_lr3.py fixes      # крок 8: fail → fix → pass, Ruff і контрольний запит для M1 і M3
    python experiments/run_lr3.py bandit     # крок 10: Bandit для R0, M3, M3-fixed
    python experiments/run_lr3.py all

Кожна копія збирається в окремій тимчасовій теці поза репозиторієм: код R0 береться
з тегу lab02-implemented (git archive), T0 — з того самого тегу, T1 — з lab3/tests.
Мутації й виправлення — патчі з experiments/mutants і experiments/fixes.
Звіти пишуться в reports/lr3/.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
REPO = LAB.parent
REPORTS = LAB / "reports" / "lr3"
RUNS = REPORTS / "runs"
R0_TAG = "lab02-implemented"
MUTANTS = {
    "M1": LAB / "experiments" / "mutants" / "m1-reopen-closed.patch",
    "M2": LAB / "experiments" / "mutants" / "m2-partial-patch.patch",
    "M3": LAB / "experiments" / "mutants" / "m3-title-binding.patch",
}
FIXES = {
    "M1": LAB / "experiments" / "fixes" / "m1-fix.patch",
    "M3": LAB / "experiments" / "fixes" / "m3-fix.patch",
}
# Очікувана поведінка на R0 і спостережувана на мутації (контрольні запити, control-mutants.txt).
EXPECTATIONS = {
    "M1": ("PATCH status OPEN для CLOSED → 409; GET → CLOSED", "200; GET → OPEN, resolution непорожня"),
    "M2": ("PATCH urgency=high, assignee_id=999 → 422; GET urgency=medium", "422; GET urgency=high"),
    "M3": ("POST title O'Brien → 201; GET → O'Brien", "POST title O'Brien → 500"),
}
# Тест T1, на якому показується цикл fail → fix → pass.
FIX_TARGETS = {
    "M1": "tests/test_status_close.py::test_closed_cannot_reopen",
    "M3": "tests/test_lr3_ai.py::test_title_exact_roundtrip",
}
# AI-тести, прийняті без змістовних правок (необов’язкове поглиблення, набір T0+AI):
# файл test_lr3_ai.py без двох тестів, у яких рев’ю змінило перевірку.
AI_ACCEPTED = "tests/test_lr3_ai.py"
AI_CHANGED = ("test_rejected_resolution_exclusive_fields", "test_certificate_issued_on_invalid")
SUITE_ARGS = {"T0+AI": ["-k", " and ".join(f"not {name}" for name in AI_CHANGED)]}
PY = sys.executable
WORK_ROOT = Path(tempfile.gettempdir()) / "lr3-work"


def clean(text: str) -> str:
    """Прибрати з логів локальні абсолютні шляхи: venv, інтерпретатор, робоча тека, репозиторій."""
    labels = (
        (Path(sys.prefix), "<venv>"),
        (Path(sys.base_prefix), "<python>"),
        (WORK_ROOT, "<work>"),
        (REPO, "<repo>"),
    )
    for path, label in labels:
        variants = {str(path), str(path.resolve())}
        # macOS: /tmp і /var — посилання на /private/...; pytest друкує шлях без /private.
        variants |= {v.removeprefix("/private") for v in variants}
        for variant in sorted(variants, key=len, reverse=True):
            text = re.sub(r"(?:\.\./)*/?" + re.escape(variant.lstrip("/")), label, text)
    # Відносний шлях до venv, якщо робоча тека лежить поруч із ним.
    return re.sub(r"(?:\.\./)+" + re.escape(Path(sys.prefix).name) + "/", "<venv>/", text)


def sh(cmd: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(root: Path, pattern: str = "*.py") -> str:
    """SHA-256 маніфесту файлів: відтворюваний ідентифікатор набору тестів до коміту."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob(pattern)):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        digest.update(f"{rel}\0{sha256_file(path)}\n".encode())
    return digest.hexdigest()


def r0_commit() -> str:
    return sh(["git", "rev-parse", f"{R0_TAG}^{{commit}}"], REPO).stdout.strip()


def export_from_tag(subdir: str, dest: Path) -> None:
    """Витягнути lab2/<subdir> з тегу R0 у dest/<subdir>."""
    raw = subprocess.run(
        ["git", "archive", "--format=tar", R0_TAG, f"lab2/{subdir}"],
        cwd=REPO,
        capture_output=True,
        check=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for member in tar.getmembers():
            member.name = member.name.removeprefix("lab2/")
            if member.name:
                tar.extract(member, dest, filter="data")


def build_copy(work: Path, name: str, suite: str, patches: tuple[Path, ...] = ()) -> Path:
    """Копія: код R0 (+ патчі), набір тестів T0 або T1, docs/ для схем контракту."""
    copy = work / name
    if copy.exists():
        shutil.rmtree(copy)
    copy.mkdir(parents=True)
    export_from_tag("app", copy)
    if suite == "T0":
        export_from_tag("tests", copy)
    else:
        shutil.copytree(LAB / "tests", copy / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        if suite == "T0+AI":
            shutil.rmtree(copy / "tests")
            export_from_tag("tests", copy)
            shutil.copy2(LAB / AI_ACCEPTED, copy / AI_ACCEPTED)
    shutil.copytree(LAB / "docs", copy / "docs")
    for patch in patches:
        result = sh(["git", "apply", "--verbose", str(patch)], copy)
        if result.returncode != 0:
            raise SystemExit(f"Патч {patch.name} не застосовано в {copy}:\n{result.stderr}")
    return copy


def suite_digest(suite: str, copy: Path) -> str:
    return tree_digest(copy / "tests")


def pytest_run(copy: Path, log: Path, extra: list[str] = ()) -> dict:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("APP_DB_PATH", None)
    cmd = [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", *extra]
    started = time.perf_counter()
    result = sh(cmd, copy, env)
    elapsed = time.perf_counter() - started
    output = result.stdout + result.stderr
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(clean(f"$ {' '.join(['python', *cmd[1:]])}\n(cwd: {copy.name})\n\n{output}"))
    counts = {key: 0 for key in ("passed", "failed", "error", "skipped")}
    summary = output.strip().splitlines()[-1] if output.strip() else ""
    for number, key in re.findall(r"(\d+) (passed|failed|errors?|skipped)", summary):
        counts["error" if key.startswith("error") else key] = int(number)
    failing = sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+)", output, re.M)))
    return {
        **counts,
        "collected": sum(counts.values()),
        "failing": failing,
        "seconds": round(elapsed, 2),
        "returncode": result.returncode,
        "summary": summary,
    }


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def baseline(work: Path) -> dict:
    """Крок 1 і підсумкова таблиця: T0 і T1 на R0, покриття та час (медіана з 3 прогонів)."""
    out = {"r0_commit": r0_commit(), "python": sys.version.split()[0], "suites": {}}
    for suite in ("T0", "T1"):
        copy = build_copy(work, f"r0-{suite.lower()}", suite)
        result = pytest_run(copy, RUNS / f"r0-{suite.lower()}.log")
        times = [result["seconds"]]
        for i in (2, 3):
            times.append(pytest_run(copy, RUNS / f"r0-{suite.lower()}-run{i}.log")["seconds"])
        cov_json = REPORTS / f"coverage-{suite.lower()}.json"
        cov = pytest_run(
            copy,
            RUNS / f"r0-{suite.lower()}-coverage.log",
            [
                "--cov=app",
                "--cov-branch",
                "--cov-report=term-missing",
                f"--cov-report=json:{cov_json}",
            ],
        )
        totals = json.loads(cov_json.read_text())["totals"]
        out["suites"][suite] = {
            "tests_sha256": suite_digest(suite, copy),
            "result": result,
            "coverage_run": cov["summary"],
            "times_s": times,
            "median_s": sorted(times)[1],
            "lines": [totals["covered_lines"], totals["num_statements"]],
            "branches": [totals["covered_branches"], totals["num_branches"]],
        }
    write_json(REPORTS / "baseline.json", out)
    return out


CONTROL_SCRIPT = r'''
import json, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app

base = {"student_id": "S-2308001", "full_name": "Тестовий Студент"}
cert = {"language": "uk", "purpose": "За місцем вимоги", "delivery_method": "digital"}
case = sys.argv[1]
with tempfile.TemporaryDirectory() as tmp:
    c = TestClient(create_app(Path(tmp) / "control.sqlite3"), raise_server_exceptions=False)
    def show(label, r):
        try:
            body = r.json()
        except ValueError:
            body = r.text
        print(label, r.status_code, json.dumps(body, ensure_ascii=False)[:300])
    if case == "M1":
        rid = c.post("/requests", json={**base, "title": "Довідка", "certificate_details": cert}).json()["id"]
        c.patch(f"/requests/{rid}", json={"request_type": "ENROLLMENT_CERTIFICATE", "type_confirmed_by": 1})
        rej = {"resolution_code": "REJECTED", "rejection_reason": "Послуга не надається.", "resolved_by": 1}
        show("close", c.post(f"/requests/{rid}/close", json={"resolution": rej}))
        show("PATCH status OPEN", c.patch(f"/requests/{rid}/status", json={"status": "OPEN"}))
        print("GET status ->", c.get(f"/requests/{rid}").json()["status"])
    elif case == "M2":
        rid = c.post("/requests", json={**base, "title": "Довідка"}).json()["id"]
        c.patch(f"/requests/{rid}", json={"assignee_id": 1})
        before = c.get(f"/requests/{rid}").json()
        print("before urgency/assignee ->", before["urgency"], before["assignee_id"])
        show("PATCH urgency=high assignee=999", c.patch(f"/requests/{rid}", json={"urgency": "high", "assignee_id": 999}))
        after = c.get(f"/requests/{rid}").json()
        print("after  urgency/assignee ->", after["urgency"], after["assignee_id"])
    elif case == "M3":
        for title in ("Save button", "O'Brien"):
            r = c.post("/requests", json={**base, "title": title})
            show(f"POST title={title!r}", r)
            if r.status_code == 201:
                print("GET title ->", repr(c.get(f"/requests/{r.json()['id']}").json()["title"]))
'''


def control(work: Path) -> None:
    """Крок 4: окремий контрольний запит для R0 і кожної мутації (поза наборами T0/T1)."""
    lines = []
    for name, patch in MUTANTS.items():
        for label, patches in (("R0", ()), (name, (patch,))):
            copy = build_copy(work, f"control-{label.lower()}-{name.lower()}", "T0", patches)
            result = sh([PY, "-c", CONTROL_SCRIPT, name], copy)
            lines.append(clean(f"=== {name}: {label} ===\n{result.stdout}{result.stderr}"))
    lines.append(
        "Патчі (SHA-256):\n"
        + "\n".join(f"{n}: {p.name} {sha256_file(p)}" for n, p in MUTANTS.items())
    )
    (REPORTS / "control-mutants.txt").write_text(
        f"R0 = {R0_TAG} = {r0_commit()}\n\n" + "\n".join(lines)
    )


def matrix(work: Path) -> list[dict]:
    """Крок 5: ті самі набори на тих самих мутаціях; виявлення — набір зелений на R0 і падає на M."""
    rows = []
    suites = ("T0", "T1", "T0+AI")
    reference = {}
    for suite in suites:
        copy = build_copy(work, f"m-r0-{suite.lower().replace('+', '-')}", suite)
        reference[suite] = pytest_run(
            copy,
            RUNS / f"r0-{suite.lower().replace('+', '-')}-ref.log",
            SUITE_ARGS.get(suite, []),
        )
    for name, patch in MUTANTS.items():
        for suite in suites:
            slug = f"{name.lower()}-{suite.lower().replace('+', '-')}"
            copy = build_copy(work, slug, suite, (patch,))
            result = pytest_run(copy, RUNS / f"{slug}.log", SUITE_ARGS.get(suite, []))
            green_on_r0 = reference[suite]["failed"] == 0 and reference[suite]["error"] == 0
            rows.append(
                {
                    "mutant": name,
                    "suite": suite,
                    "r0_commit": r0_commit()[:7],
                    "patch_sha256": sha256_file(patch)[:12],
                    "tests_sha256": suite_digest(suite, copy)[:12],
                    "expected_r0": EXPECTATIONS[name][0],
                    "observed_mutant": EXPECTATIONS[name][1],
                    "r0_result": reference[suite]["summary"],
                    "m_result": result["summary"],
                    "detected": "так" if green_on_r0 and result["failing"] else "ні",
                    "failing_tests": " ".join(result["failing"]),
                    "log": f"runs/{slug}.log",
                }
            )
    with (REPORTS / "matrix.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def fixes(work: Path) -> None:
    """Крок 8: той самий тест до й після виправлення, повний T1 двічі після виправлення."""
    report = {}
    for name, fix in FIXES.items():
        target = FIX_TARGETS[name]
        before_r0 = pytest_run(
            build_copy(work, f"fix-{name.lower()}-r0", "T1"),
            RUNS / f"fix-{name.lower()}-target-r0.log",
            [target],
        )
        broken = build_copy(work, f"fix-{name.lower()}-before", "T1", (MUTANTS[name],))
        before = pytest_run(broken, RUNS / f"fix-{name.lower()}-target-before.log", [target])
        fixed = build_copy(work, f"fix-{name.lower()}-after", "T1", (MUTANTS[name], fix))
        after = pytest_run(fixed, RUNS / f"fix-{name.lower()}-target-after.log", [target])
        full1 = pytest_run(fixed, RUNS / f"fix-{name.lower()}-t1-after-run1.log")
        full2 = pytest_run(fixed, RUNS / f"fix-{name.lower()}-t1-after-run2.log")
        ruff_cmd = [PY, "-m", "ruff", "check", "app", "tests", "--select", "E4,E7,E9,F,I"]
        ruff = sh(ruff_cmd, fixed)
        (RUNS / f"fix-{name.lower()}-ruff.log").write_text(
            clean(f"$ python {' '.join(ruff_cmd[1:])}\n(cwd: {fixed.name})\n\n{ruff.stdout}{ruff.stderr}")
        )
        control_out = sh([PY, "-c", CONTROL_SCRIPT, name], fixed)
        (RUNS / f"fix-{name.lower()}-control.log").write_text(
            clean(f"=== {name}: після виправлення ===\n{control_out.stdout}{control_out.stderr}")
        )
        report[name] = {
            "target": target,
            "tests_sha256": tree_digest(fixed / "tests"),
            "mutant_patch_sha256": sha256_file(MUTANTS[name]),
            "fix_patch_sha256": sha256_file(fix),
            "target_on_r0": before_r0["summary"],
            "target_before_fix": before["summary"],
            "target_after_fix": after["summary"],
            "t1_after_fix_run1": full1["summary"],
            "t1_after_fix_run2": full2["summary"],
            "ruff_after_fix": ruff.stdout.strip().splitlines()[-1] if ruff.stdout.strip() else "",
            "ruff_returncode": ruff.returncode,
            "control_after_fix": f"runs/fix-{name.lower()}-control.log",
        }
    write_json(REPORTS / "fixes.json", report)


def bandit(work: Path) -> None:
    """Крок 10: однакова версія Bandit і однакові параметри для R0, M3 і виправленої M3."""
    targets = {
        "bandit-r0.json": build_copy(work, "bandit-r0", "T0"),
        "bandit-m3.json": build_copy(work, "bandit-m3", "T0", (MUTANTS["M3"],)),
        "bandit-m3-fixed.json": build_copy(
            work, "bandit-m3-fixed", "T0", (MUTANTS["M3"], FIXES["M3"])
        ),
    }
    summary = {}
    for report, copy in targets.items():
        out = REPORTS / report
        result = sh([PY, "-m", "bandit", "-r", "app", "-f", "json", "-o", str(out)], copy)
        data = json.loads(out.read_text())
        summary[report] = {
            "returncode": result.returncode,
            "app_sha256": tree_digest(copy / "app"),
            "issues": [
                f"{i['test_id']} {i['issue_severity']}/{i['issue_confidence']} "
                f"{i['filename']}:{i['line_number']}"
                for i in data["results"]
            ],
        }
    write_json(REPORTS / "bandit-summary.json", summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "step", choices=["baseline", "control", "matrix", "fixes", "bandit", "all"]
    )
    parser.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "lr3-work")
    args = parser.parse_args()
    global WORK_ROOT
    WORK_ROOT = args.work
    REPORTS.mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    steps = {
        "baseline": baseline,
        "control": control,
        "matrix": matrix,
        "fixes": fixes,
        "bandit": bandit,
    }
    for name in steps if args.step == "all" else [args.step]:
        print(f"== {name}")
        result = steps[name](args.work)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])


if __name__ == "__main__":
    main()
