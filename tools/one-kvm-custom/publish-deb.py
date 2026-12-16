#!/usr/bin/env python3
"""发布一个 deb 到下载目录。

- 文件放到 deb/<version>/<文件名>
- 计算 sha256 / size
- 更新 deb/index.json（原子写）
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys

BASE = pathlib.Path("/root/zfile/ssd/one-kvm")
DEB_DIR = BASE / "deb"


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deb", required=True)
    ap.add_argument("--version")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    deb = pathlib.Path(args.deb)
    if not deb.is_file():
        die(f"deb not found: {deb}")

    m = re.match(r"one-kvm_([0-9]+\.[0-9]+\.[0-9]+(?:~beta)?)_([a-z0-9]+)\.deb$", deb.name)
    if not m:
        die("deb filename must look like one-kvm_<x.y.z>_arm64.deb")
    version = args.version or m.group(1)
    if version != m.group(1):
        die(f"version mismatch: arg={version} file={m.group(1)}")

    dest_dir = DEB_DIR / version
    dest = dest_dir / deb.name
    if dest.exists() and not args.force:
        die(f"{version} already published; use --force to republish")

    dest_dir.mkdir(parents=True, exist_ok=True)
    if deb.resolve() != dest.resolve():
        shutil.copy2(deb, dest)

    entry = {
        "version": version,
        "url": f"/deb/{version}/{dest.name}",
        "sha256": sha256(dest),
        "size": dest.stat().st_size,
        "published_at": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }

    index_path = DEB_DIR / "index.json"
    index = (
        json.loads(index_path.read_text(encoding="utf-8"))
        if index_path.exists()
        else {"debs": []}
    )
    debs = [d for d in index.get("debs", []) if d.get("version") != version]
    debs.append(entry)
    debs.sort(key=lambda d: [int(x) for x in re.findall(r"\d+", d["version"])])
    index["debs"] = debs
    atomic_json(index_path, index)

    print(f"published deb {version}")
    for key in ("url", "sha256", "size"):
        print(f"  {key}: {entry[key]}")
    print("index: https://dl.runyf.cn/one-kvm/deb/index.json")


if __name__ == "__main__":
    main()
