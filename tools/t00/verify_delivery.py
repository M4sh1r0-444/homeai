"""Check T00 documentation, locks and machine evidence without running later stages."""
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/test-reports/evidence"
(EVIDENCE / "t00-delivery.json").write_text('{"status":"running"}\n', encoding="utf-8")
DOCS = [ROOT / name for name in [
    "docs/00-课程设计完成方案.md", "docs/04-任务与验收清单.md",
    "docs/reviews/T00-技术与来源决策.md", "docs/test-reports/T00.md", "tools/t00/README.md",
]]
link_count = 0
for doc in DOCS:
    for raw in re.findall(r"\[[^\]]*\]\(([^)]+)\)", doc.read_text(encoding="utf-8-sig")):
        if re.match(r"(?:https?://|#)", raw):
            continue
        target = raw.split("#")[0]
        assert (doc.parent / target).exists(), f"broken link in {doc}: {raw}"
        link_count += 1

task_text = DOCS[1].read_text(encoding="utf-8")
cards = re.findall(r"### (T\d\d)[^\n]*\n(.*?)(?=\n### T|\n## 4)", task_text, re.DOTALL)
assert len(cards) == 18
for task, body in cards:
    expected = "已验收" if task == "T00" else "待开始"
    assert f"状态：{expected}" in body, f"unexpected state for {task}"

package = json.loads((ROOT / "tools/t00/package.json").read_text())
lock = json.loads((ROOT / "tools/t00/package-lock.json").read_text())
assert lock["lockfileVersion"] == 3
direct_licenses = {}
for name, exact in (package["dependencies"] | package["devDependencies"]).items():
    assert re.fullmatch(r"\d+\.\d+\.\d+", exact), name
    resolved = lock["packages"][f"node_modules/{name}"]
    assert exact == resolved["version"] and resolved["integrity"]
    direct_licenses[name] = {"version": exact, "license": resolved.get("license")}
python_lock = (ROOT / "tools/t00/requirements.lock").read_text()
python_packages = re.findall(r"^([a-z0-9_.-]+)==[^\n]+\n((?:[ \t]+[^\n]*\n)*)", python_lock, re.MULTILINE)
assert python_packages and all("--hash=sha256:" in body for _, body in python_packages)

env = json.loads((EVIDENCE / "t00-environment.json").read_text(encoding="utf-8-sig"))
assert not any(env["futureT01Entries"].values())
assert not env["authenticatedDatabaseConnectionAttempted"]
browser = json.loads((EVIDENCE / "t00-browser.json").read_text())
assert len(browser["results"]) == 2
for row in browser["results"]:
    assert row["objectCount"] == 50 and len(row["fpsPerSecond"]) == 10
    assert min(row["fpsPerSecond"]) == row["minimumFps"] >= 30
    assert row["overlayLeavesDocumentUnchanged"] and not row["pageErrors"]

result = {
    "checkedAt": datetime.now(UTC).isoformat(),
    "localMarkdownLinksChecked": link_count,
    "taskStates": {task: "已验收" if task == "T00" else "待开始" for task, _ in cards},
    "nodeDirectDependencyMetadata": direct_licenses,
    "pythonLockedDistributionCount": len(python_packages),
    "stage01EntriesAbsent": True, "evidenceConsistent": True,
}
(EVIDENCE / "t00-delivery.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# Fingerprints are the local version identifier because the workspace has no Git metadata.
files = set(DOCS)
files.update(p for p in (ROOT / "tools/t00").iterdir() if p.is_file())
files.update((ROOT / "tools/t00/src").glob("*"))
files.update(p for p in EVIDENCE.iterdir() if p.is_file() and p.name != "t00-files.sha256")
secret_pattern = re.compile(rb"(?:sk-[A-Za-z0-9]{24,}|ghp_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")
lines = []
for path in sorted(files):
    data = path.read_bytes()
    if path.suffix != ".png":
        assert not secret_pattern.search(data), f"credential-like value in {path}"
    lines.append(f"{hashlib.sha256(data).hexdigest()}  {path.relative_to(ROOT).as_posix()}")
(EVIDENCE / "t00-files.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(json.dumps({"localLinks": link_count, "taskCards": len(cards),
                  "fingerprintedFiles": len(lines), "credentialPatternMatches": 0,
                  "laterStageEntriesAbsent": True, "status": "passed"}, ensure_ascii=False))
