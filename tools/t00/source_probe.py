"""Inspect public source metadata in memory; never vendor Home3D code."""
import argparse
import hashlib
import io
import json
import re
import subprocess
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "https://github.com/lohith9/Home_View"
BASELINE_COMMIT = "392bb92cbb5cf13a673795193aadb5e9c62b5bfe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default=BASELINE_COMMIT)
    args = parser.parse_args()
    result = subprocess.run(
        ["git", "ls-remote", f"{REPO}.git", "refs/heads/main"],
        check=True, text=True, capture_output=True, timeout=40,
    )
    observed_main = result.stdout.split()[0]
    commit = args.commit
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("unexpected Git commit")
    url = f"https://codeload.github.com/lohith9/Home_View/zip/{commit}"
    request = urllib.request.Request(url, headers={"User-Agent": "homeai-t00-source-check"})
    with urllib.request.urlopen(request, timeout=40) as response:
        data = response.read(20_000_001)
    if len(data) > 20_000_000:
        raise ValueError("source archive exceeds inspection limit")
    archive = zipfile.ZipFile(io.BytesIO(data))
    prefix = f"Home_View-{commit}/"
    names = [n[len(prefix):] for n in archive.namelist() if n.startswith(prefix)]
    # Exclude vendored dependencies if ever present; inspect repository-owned notices.
    notices = [n for n in names if "node_modules/" not in n and
               re.search(r"(^|/)(licen[sc]e[^/]*|copying[^/]*|notice[^/]*)$", n, re.IGNORECASE)]
    package = json.loads(archive.read(prefix + "frontend/package.json"))
    readme = archive.read(prefix + "README.md").decode("utf-8")
    evidence = {
        "checkedAt": datetime.now(UTC).isoformat(),
        "repository": REPO, "commit": commit, "observedMainCommit": observed_main,
        "fixedSource": f"{REPO}/tree/{commit}",
        "archiveUrl": url, "archiveSha256": hashlib.sha256(data).hexdigest(),
        "trackedFileCount": sum(bool(n) and not n.endswith("/") for n in names),
        "licenseNoticePaths": notices,
        "frontendPackageLicense": package.get("license"),
        "readmeLicenseKeywordPresent": bool(re.search(r"licen[sc]e|copyright|permission", readme, re.IGNORECASE)),
        "rootPaths": sorted(n for n in names if n and "/" not in n.rstrip("/")),
        "adoption": "not_adopted_pending_review" if notices or package.get("license") else "rejected_without_license_evidence",
        "archiveRetained": False,
    }
    target = ROOT / "docs/test-reports/evidence/t00-home3d.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
