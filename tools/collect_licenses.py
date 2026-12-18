#!/usr/bin/env python3
"""Copy public license notices from this interpreter's installed distributions.

Run from the project virtual environment. No package installation, source-tree
mutation, private user-file discovery, or license grant is performed. Optional
network requests use a fixed list of upstream-controlled public URLs.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "licenses"
MANIFEST = OUT / "SOURCES.json"
LEGAL_NAME = re.compile(
    r"^(?:(?:licen[cs]e|copying|notice|authors?|copyright)(?:$|[._-])|licenseref-)",
    re.IGNORECASE,
)
OFFICIAL = (
    ("LGPL-3.0.txt", "https://www.gnu.org/licenses/lgpl-3.0.txt", "license"),
    ("GPL-3.0.txt", "https://www.gnu.org/licenses/gpl-3.0.txt", "license"),
    ("GPL-2.0.txt", "https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt", "license"),
    ("AGPL-3.0.txt", "https://www.gnu.org/licenses/agpl-3.0.txt", "license"),
    ("FDL-1.3.txt", "https://www.gnu.org/licenses/fdl-1.3.txt", "license"),
    ("qt-for-python-licenses.html", "https://doc.qt.io/qtforpython-6/licenses.html", "documentation"),
    ("qt-licensing.html", "https://doc.qt.io/qt-6/licensing.html", "documentation"),
    ("qt-third-party.html", "https://doc.qt.io/qt-6/licenses-used-in-qt.html", "documentation"),
    ("pyside-6.12.1-LGPL-3.0-only.txt", "https://code.qt.io/cgit/pyside/pyside-setup.git/plain/LICENSES/LGPL-3.0-only.txt?h=v6.12.1", "versioned-license"),
)
ALLOWED_HOSTS = {"www.gnu.org", "doc.qt.io", "code.qt.io"}
BUILD = {"altgraph", "packaging", "pefile", "pip", "pyinstaller", "pyinstaller-hooks-contrib", "pywin32-ctypes", "setuptools"}
TEST = {"colorama", "iniconfig", "pluggy", "pygments", "pytest"}
EXCLUDED = {"numpy", "pillow", "pyside6-pdf", "pyside6-webengine"}


def normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def destination(relative: str) -> Path:
    target = OUT / relative
    if not target.resolve().is_relative_to(OUT.resolve()):
        raise ValueError(f"Output escapes licenses/: {relative}")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def artifact(path: Path, source: dict) -> dict:
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": digest(path),
        "source": source,
    }


def copy_license(source: Path, relative: str, provenance: dict) -> dict:
    target = destination(relative)
    shutil.copyfile(source, target)
    return artifact(target, provenance)


class TextSnapshot(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.suppressed = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in {"script", "style"}:
            self.suppressed += 1
        if tag in {"p", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.suppressed = max(0, self.suppressed - 1)

    def handle_data(self, data: str) -> None:
        if not self.suppressed:
            self.parts.append(data)


def fetch_official(entry: tuple[str, str, str]) -> tuple[dict, list[dict]]:
    filename, url, kind = entry
    record = {"url": url, "kind": kind, "purpose": "Supplemental text or public licensing evidence; does not attest to installed binary provenance."}
    try:
        request = Request(url, headers={"User-Agent": "Dadan-license-inventory/1.0"})
        with urlopen(request, timeout=15) as response:
            final_url = response.geturl()
            if urlparse(final_url).hostname not in ALLOWED_HOSTS:
                raise ValueError("Redirect left the fixed upstream host allowlist")
            content = response.read(5_000_001)
            if len(content) > 5_000_000:
                raise ValueError("Public document exceeds 5 MB limit")
            content_type = response.headers.get("Content-Type", "")
        if kind.endswith("license") and (b"<html" in content[:1000].lower() or len(content) < 1000):
            raise ValueError("Upstream response is not a full plain-text license")
        path = destination("official/" + filename)
        path.write_bytes(content)
        provenance = {"kind": "official-url", "url": url, "final_url": final_url}
        results = [artifact(path, provenance)]
        record.update({"status": "downloaded", "final_url": final_url, "path": results[0]["path"], "content_type": content_type, "sha256": results[0]["sha256"]})
        if kind == "documentation":
            parser = TextSnapshot()
            parser.feed(content.decode("utf-8", errors="replace"))
            text = re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts))
            text_path = destination("official/" + filename.removesuffix(".html") + ".txt")
            text_path.write_text(text, encoding="utf-8")
            results.append(artifact(text_path, {"kind": "derived-official-documentation", "url": url, "derived_from": results[0]["path"]}))
        return record, results
    except Exception as error:
        record.update({"status": "unavailable", "error": f"{type(error).__name__}: {error}"})
        return record, []


def role(name: str) -> str:
    key = normalized(name)
    if key in BUILD:
        return "build/environment tooling; PyInstaller bootloader exception must be retained if frozen"
    if key in TEST:
        return "test/environment tooling"
    if key in EXCLUDED:
        return "installed; excluded by current packaging intent; verify actual bundle"
    return "runtime or Qt runtime dependency; verify actual bundle"


def collect(fetch: bool) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict] = []
    packages: list[dict] = []
    distributions = sorted(metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower())
    for dist in distributions:
        name = dist.metadata["Name"]
        if not name:
            continue
        item = {
            "name": name,
            "version": dist.version,
            "license_expression": dist.metadata.get("License-Expression"),
            "license_field": dist.metadata.get("License"),
            "license_classifiers": [value for value in dist.metadata.get_all("Classifier", []) if value.startswith("License ::")],
            "declared_license_files": dist.metadata.get_all("License-File", []),
            "project_urls": dist.metadata.get_all("Project-URL", []),
            "home_page": dist.metadata.get("Home-page"),
            "role": role(name),
            "copied_files": [],
            "missing_files": [],
        }
        for record_path in sorted(dist.files or [], key=str):
            if not LEGAL_NAME.match(record_path.name):
                continue
            if record_path.suffix.lower() in {".py", ".pyc", ".pyd", ".dll", ".exe"}:
                continue
            source = Path(dist.locate_file(record_path)).resolve()
            if not source.is_relative_to(Path(sys.prefix).resolve()):
                item["missing_files"].append({"record_path": str(record_path), "reason": "outside current virtual environment"})
                continue
            if not source.is_file():
                item["missing_files"].append({"record_path": str(record_path), "reason": "listed by distribution but absent"})
                continue
            relative = f"packages/{normalized(name)}-{dist.version}/{record_path.as_posix()}"
            copied = copy_license(source, relative, {"kind": "installed-distribution", "distribution": name, "version": dist.version, "record_path": record_path.as_posix()})
            artifacts.append(copied)
            item["copied_files"].append(copied["path"])
        if normalized(name) in {"pyside6", "pyside6-essentials", "pyside6-addons", "pyside6-pdf", "pyside6-webengine", "shiboken6"}:
            item["review"] = "Metadata offers LGPL/GPL choices, but installed wheel legal files contain only LicenseRef-Qt-Commercial.txt. Supplemental GNU text does not prove exact Qt binary/module/third-party compliance."
        packages.append(item)

    root_license = ROOT / "LICENSE"
    if root_license.is_file():
        artifacts.append(copy_license(root_license, "project/AGPL-3.0.txt", {"kind": "project-file", "path": "LICENSE", "basis": "project license specified by owner"}))
    runtime_license = Path(sys.base_prefix) / "LICENSE.txt"
    runtime = {"implementation": sys.implementation.name, "version": sys.version.split()[0], "license_source": "interpreter base-prefix/LICENSE.txt"}
    if runtime_license.is_file():
        copied = copy_license(runtime_license, f"python-{sys.version.split()[0]}/LICENSE.txt", {"kind": "python-runtime", "path": "base-prefix/LICENSE.txt", "upstream": "https://docs.python.org/3/license.html"})
        artifacts.append(copied)
        runtime["copied_license"] = copied["path"]
    else:
        runtime["unresolved"] = "No LICENSE.txt found beside the installed interpreter"

    public_sources: list[dict] = []
    if fetch:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for record, downloaded in pool.map(fetch_official, OFFICIAL):
                public_sources.append(record)
                artifacts.extend(downloaded)
    elif MANIFEST.is_file():
        previous = json.loads(MANIFEST.read_text(encoding="utf-8"))
        public_sources = previous.get("official_sources", [])
        artifacts.extend(item for item in previous.get("artifacts", []) if item["source"]["kind"] in {"official-url", "derived-official-documentation"} and (ROOT / item["path"]).is_file())

    binaries: list[dict] = []
    executable = ROOT / "dist" / "大蛋小助手.exe"
    if executable.is_file():
        from PyInstaller.archive.readers import CArchiveReader
        binaries.append({"path": executable.relative_to(ROOT).as_posix(), "bytes": executable.stat().st_size})
        for name, entry in sorted(CArchiveReader(str(executable)).toc.items()):
            if Path(name).suffix.lower() in {".dll", ".pyd", ".exe"}:
                binaries.append({"path": "onefile/" + Path(name).as_posix(), "bytes": entry[2]})

    manifest = {
        "schema_version": 1,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Installed distribution legal files, interpreter license, project license and fixed upstream supplemental documents; not a complete native dependency SBOM or clearance for distribution.",
        "runtime": runtime,
        "distributions": packages,
        "official_sources": public_sources,
        "artifacts": artifacts,
        "bundle_binary_snapshot": binaries,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# 已安装依赖许可清单", "", "本目录为许可原文与来源证据。公开发行审核尚未完成，见 [THIRD_PARTY.md](../THIRD_PARTY.md) 与 [NOTICE.md](../NOTICE.md)。", "", "逐文件来源、原始 distribution RECORD 路径、SHA256、官方 URL 与抓取失败记录见 [SOURCES.json](SOURCES.json)。许可文件按原字节复制；上游补充文本与 wheel 自带文本分别保存。", "", "| Distribution | 版本 | Metadata 许可 | 已复制文件数 | 许可文件入口 |", "| --- | --- | --- | ---: | --- |"]
    for item in packages:
        expression = item["license_expression"] or item["license_field"] or "见原文"
        first = item["copied_files"][0] if item["copied_files"] else None
        link = f"[原文]({first.removeprefix('licenses/')})" if first else "**缺失**"
        lines.append(f"| {item['name']} | {item['version']} | {expression.replace('|', '\\|')} | {len(item['copied_files'])} | {link} |")
    lines.extend(["", f"Python {runtime['version']} 的许可入口：[{runtime.get('copied_license', '未找到')}]({runtime.get('copied_license', '').removeprefix('licenses/')})。", "", "构建工具与测试依赖也列入环境清单，并不表示它们均进入交付包；当前包内原生二进制文件名快照保存在来源清单。Qt/C++ 第三方组件、来源和对应源码仍需逐件核对。", "", "Qt 文档快照保留原始版权与许可声明，依其 GNU FDL 1.3 条款使用；对应文本见 [FDL-1.3.txt](official/FDL-1.3.txt)。同名 .txt 文件仅由 HTML 提取正文，来源和变换记录在 SOURCES.json。", "", "## 官方补充材料", ""])
    for source in public_sources:
        lines.append(f"- {source['status']}: [{source['url']}]({source['url']})" + (f" → [{Path(source['path']).name}]({source['path'].removeprefix('licenses/')})" if source.get("path") else f"；{source.get('error', '')}"))
    (OUT / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"distributions": len(packages), "artifacts": len(artifacts), "missing_distribution_legal_files": sum(not p["copied_files"] for p in packages), "official_downloaded": sum(s["status"] == "downloaded" for s in public_sources), "official_unavailable": [s for s in public_sources if s["status"] != "downloaded"], "runtime": runtime, "bundle_binaries": len(binaries)}, ensure_ascii=False, indent=2))


def verify() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    failures: list[str] = []
    current = {d.metadata["Name"]: d for d in metadata.distributions()}
    expected = {d["name"]: d["version"] for d in manifest["distributions"]}
    if {name: dist.version for name, dist in current.items()} != expected:
        failures.append("Installed distribution inventory differs; re-run collection")
    for item in manifest["artifacts"]:
        path = ROOT / item["path"]
        if not path.is_file() or digest(path) != item["sha256"]:
            failures.append(f"Missing or changed copied artifact: {item['path']}")
            continue
        source = item["source"]
        original: Path | None = None
        if source["kind"] == "installed-distribution":
            dist = current.get(source["distribution"])
            if dist:
                original = Path(dist.locate_file(source["record_path"]))
        elif source["kind"] == "project-file":
            original = ROOT / source["path"]
        elif source["kind"] == "python-runtime":
            original = Path(sys.base_prefix) / "LICENSE.txt"
        if original is not None and (not original.is_file() or digest(original) != item["sha256"]):
            failures.append(f"Copied file differs from original: {item['path']}")
    print(json.dumps({"artifacts_checked": len(manifest["artifacts"]), "distributions_checked": len(expected), "failures": failures}, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-official", action="store_true", help="Fetch the fixed official GNU/Qt source list")
    parser.add_argument("--verify", action="store_true", help="Check copied hashes, original byte identity and distribution inventory without writes")
    arguments = parser.parse_args()
    if arguments.verify:
        verify()
    else:
        collect(arguments.fetch_official)
