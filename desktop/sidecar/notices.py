"""함께 싣는 공개 소프트웨어의 저작권 고지를 한 파일로 — univ_us_local/frontend/out/licenses.txt

    <빌드용 .venv 의 python> desktop/sidecar/notices.py        (build.py 가 화면을 만든 뒤, 묶기 전에 부른다)

설명서 첫 화면 맨 아래 '오픈소스 고지'가 이 파일을 연다. 받은 사람에게 저작권 표시와 라이선스 글을 함께 주는 것이
거의 모든 공개 소프트웨어의 사용 조건이라, 손으로 적지 않고 **실제로 들어가는 것**에서 모은다.
  - 화면: package-lock.json 의 실행용 꾸러미 (개발용 · 우리가 쓰지 않는 선택 꾸러미는 뺀다)
  - 로컬 서버: requirements.txt 의 실행용 줄과 그것이 끌어오는 것, 파이썬 자체, Playwright 가 데리고 오는 Node
  - 앱 껍데기: 이 OS 용으로 묶이는 Rust 꾸러미 (cargo 가 없으면 빼고 알린다 — 설치 파일을 만드는 기계에는 늘 있다)
같은 글은 한 번만 싣는다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FRONTEND = REPO / "univ_us_local" / "frontend"
TAURI = REPO / "desktop" / "src-tauri"
OUT = FRONTEND / "out" / "licenses.txt"

LICENSE_FILE = re.compile(r"(?i)^(un)?licen[cs]es?\b|^copying|^notice|^copyright|^ofl")
NOT_SHIPPED = {"pyinstaller", "pytest", "httpx"}             # requirements.txt 의 개발용 — 묶이지 않는다
STYLE = ["tailwindcss"]                                     # 개발용이지만 만들어 낸 모양(css)이 화면에 들어간다

HEAD = """유니버스가 함께 싣는 공개 소프트웨어

유니버스는 아래 공개 소프트웨어 덕분에 만들 수 있었습니다. 이름마다 버전, 라이선스, 주소를 적고
그 아래에 저작권 표시와 라이선스 글을 그대로 실었습니다.

"""
LATER = """앱을 쓰면서 따로 내려받는 것 (설치 파일에는 들어 있지 않습니다)
- Chromium (학교 로그인 창) — BSD-3-Clause 등 — https://www.chromium.org
- llama.cpp (대화 모델을 돌리는 프로그램) — MIT — https://github.com/ggml-org/llama.cpp
- univus-f9 (대화 모델, Qwen3-4B 를 이어서 학습) — Apache-2.0 — https://huggingface.co/HARAM9/univus-f9-gguf
"""


class Item:
    def __init__(self, name: str, version: str, license_: str, url: str, texts: list[str]):
        self.name, self.version, self.license, self.url = name, version, license_ or "(글 참고)", url
        self.texts = [t for t in texts if t.strip()]

    def line(self) -> str:
        return " — ".join(x for x in (f"{self.name} {self.version}".strip(), self.license, self.url) if x)


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n").strip("\n﻿")


def _texts(folder: Path) -> list[str]:
    return [_read(f) for f in sorted(folder.iterdir()) if f.is_file() and LICENSE_FILE.search(f.name)] if folder.is_dir() else []


def _repo(value) -> str:
    url = value.get("url", "") if isinstance(value, dict) else value or ""
    url = re.sub(r"^git\+|\.git$", "", url)
    return f"https://github.com/{url}" if re.fullmatch(r"[\w.-]+/[\w.-]+", url) else url


def screen() -> list[Item]:
    """화면(정적으로 내보낸 것)에 들어가는 npm 꾸러미."""
    packages = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    out = []
    for path, info in sorted(packages.items()):
        name = path.rpartition("node_modules/")[2]
        if not path or info.get("optional") or info.get("devOptional") or (info.get("dev") and name not in STYLE):
            continue
        folder = FRONTEND / path
        pkg = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        out.append(Item(name, info["version"], info.get("license", ""), _repo(pkg.get("repository")) or pkg.get("homepage", ""),
                        _texts(folder) or _texts(folder / "dist")))
    return out


def _runtime() -> list[str]:
    """requirements.txt 의 실행용 줄에서 시작해 실제로 설치되어 묶이는 파이썬 꾸러미."""
    from packaging.requirements import Requirement

    lines = (line.split("#")[0].strip() for line in (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines())
    todo = [r for r in (Requirement(line) for line in lines if line and not line.startswith("-")) if r.name not in NOT_SHIPPED]
    found: dict[str, None] = {}
    while todo:
        r = todo.pop()
        name = re.sub(r"[-_.]+", "-", r.name).lower()
        if name in found or (r.marker and not r.marker.evaluate({"extra": ""})):
            continue
        found[name] = None
        todo += map(Requirement, metadata.requires(name) or [])
    return sorted(found)


def server() -> list[Item]:
    """로컬 서버에 묶이는 것 — 파이썬 꾸러미 · 파이썬 · Playwright 의 Node · PyInstaller 의 실행 머리."""
    out = []
    for name in [*_runtime(), "pyinstaller"]:
        dist = metadata.distribution(name)
        info = dist.metadata
        files = [Path(str(dist.locate_file(f))) for f in dist.files or [] if ".dist-info" in str(f) and LICENSE_FILE.search(Path(str(f)).name)]
        urls = dict(u.split(", ", 1) for u in info.get_all("Project-URL") or [] if ", " in u)
        url = next((urls[k] for k in urls if re.search(r"(?i)source|repo|home|code", k)), info.get("Home-page") or next(iter(urls.values()), ""))
        kind = info.get("License-Expression") or next((c.rpartition(" :: ")[2] for c in info.get_all("Classifier") or [] if c.startswith("License ::")),
                                                      (info.get("License") or "").split("\n")[0][:60])
        out.append(Item(info["Name"], dist.version, kind, url, [_read(f) for f in files if f.is_file()]))
    home, std = Path(sys.base_prefix), Path(json.__file__).parents[1]
    python = next((f for d in (home, std, std.parent) for n in ("LICENSE.txt", "LICENSE") if (f := d / n).is_file()), None)
    out.append(Item("Python", sys.version.split()[0], "PSF-2.0", "https://docs.python.org/3/license.html", [_read(python)] if python else []))
    driver = Path(str(metadata.distribution("playwright").locate_file("playwright"))) / "driver"
    out.append(Item("Node.js (Playwright 가 씀)", "", "MIT", "https://nodejs.org", _texts(driver)))
    third = driver / "package" / "ThirdPartyNotices.txt"
    out.append(Item("Playwright 드라이버", "", "Apache-2.0", "https://github.com/microsoft/playwright",
                    _texts(driver / "package") + ([_read(third)] if third.is_file() else [])))
    return out


def shell() -> list[Item]:
    """앱 껍데기(Tauri)에 묶이는 Rust 꾸러미 — 이 OS 용, 만들 때만 쓰는 것은 뺀다."""
    if not shutil.which("cargo"):
        print("주의: cargo 가 없어 앱 껍데기(Rust)의 고지는 빠집니다 — 설치 파일을 만드는 기계에서는 Rust 를 설치하세요", file=sys.stderr)
        return []
    host = re.search(r"host: (\S+)", subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True).stdout).group(1)
    raw = subprocess.run(["cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", host],
                         cwd=TAURI, stdout=subprocess.PIPE, check=True).stdout
    meta = json.loads(raw)
    packages = {p["id"]: p for p in meta["packages"]}
    nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
    root = meta["resolve"]["root"]
    seen, todo = set(), [root]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo += [d["pkg"] for d in nodes[node]["deps"] if any(k["kind"] is None for k in d["dep_kinds"])]
    chosen = sorted((packages[i] for i in seen - {root}), key=lambda p: (p["name"], p["version"]))
    return [Item(p["name"], p["version"], p["license"] or "", p["repository"] or p["homepage"] or "", _texts(Path(p["manifest_path"]).parent)) for p in chosen]


def render(groups: list[tuple[str, list[Item]]]) -> str:
    out = [HEAD]
    texts: dict[str, tuple[str, list[str]]] = {}
    for title, items in groups:
        if items:
            out.append(f"{title} ({len(items)}개)\n" + "\n".join(f"- {i.line()}" for i in items) + "\n\n")
        for i in items:
            for t in i.texts:
                texts.setdefault(re.sub(r"\s+", " ", t).strip(), (t, []))[1].append(i.name)
    out.append(LATER + "\n\n저작권 표시와 라이선스 글\n")
    for body, names in sorted(texts.values(), key=lambda v: v[1][0].lower()):
        out.append(f"\n{'=' * 78}\n{', '.join(dict.fromkeys(names))}\n{'=' * 78}\n\n{body}\n")
    return "".join(out)


def main() -> int:
    if not OUT.parent.is_dir():
        print(f"없음: {OUT.parent} — 화면을 먼저 만드세요 (npm run build)", file=sys.stderr)
        return 1
    groups = [("화면", screen()), ("로컬 서버", server()), ("앱 껍데기", shell())]
    OUT.write_text(render(groups), encoding="utf-8", newline="\n")
    counts = " · ".join(f"{t} {len(i)}개" for t, i in groups)
    print(f"오픈소스 고지 — {counts} · {OUT.stat().st_size // 1024}KB → {OUT.relative_to(REPO)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
