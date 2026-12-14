#!/usr/bin/env python3
"""发布一个底包到更新通道。

底包不设版本号，按 “内核版本 + 构建日期” 标识：
- 镜像放到 base/<model>/<kernel>-<stamp>/
- 计算 sha256 / size
- 更新 v1/base.json（原子写，只作记录；应用不再联网比较）
- notes 为空拒绝发布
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
V1 = BASE / "v1"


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
    ap.add_argument("--model", required=True)
    ap.add_argument("--kernel", required=True, help="e.g. 6.1.174-rk35xx-ophub")
    ap.add_argument("--stamp", required=True, help="构建日期 YYYYMMDD")
    ap.add_argument("--image", required=True)
    ap.add_argument("--notes-file", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if not re.fullmatch(r"\d{8}", args.stamp):
        die("stamp must be YYYYMMDD")

    image = pathlib.Path(args.image)
    if not image.is_file():
        die(f"image not found: {image}")
    if args.kernel not in image.name or args.stamp not in image.name:
        die(
            "image filename must contain kernel and stamp: "
            f"{args.model}-base-{args.kernel}-{args.stamp}.img.xz"
        )

    notes = [
        line.strip()
        for line in pathlib.Path(args.notes_file).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not notes:
        die("notes are empty; refusing to publish")

    key = f"{args.kernel}-{args.stamp}"
    manifest_path = V1 / "base.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"models": {}}
    )
    models = manifest.setdefault("models", {})
    current = models.get(args.model)
    if current and current.get("key") == key and not args.force:
        die(f"{args.model} {key} already published; use --force to republish")

    dest_dir = BASE / "base" / args.model / key
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / image.name
    shutil.copy2(image, dest)
    (dest_dir / "NOTES.md").write_text(
        f"# {args.model} base {key}\n\n" + "\n".join(f"- {n}" for n in notes) + "\n",
        encoding="utf-8",
    )

    entry = {
        "key": key,
        "kernel": args.kernel,
        "built_at": f"{args.stamp[0:4]}-{args.stamp[4:6]}-{args.stamp[6:8]}",
        "url": f"/base/{args.model}/{key}/{dest.name}",
        "sha256": sha256(dest),
        "size": dest.stat().st_size,
        "notes": notes,
        "published_at": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }
    models[args.model] = entry
    atomic_json(manifest_path, manifest)

    print(f"published base {args.model} {key}")
    for field in ("url", "sha256", "size"):
        print(f"  {field}: {entry[field]}")
    print("meta: https://dl.runyf.cn/one-kvm/v1/base.json")


if __name__ == "__main__":
    main()
