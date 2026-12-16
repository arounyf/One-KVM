#!/usr/bin/env python3
"""7 天无人发新版则自动把 beta 提升为 stable。

规则：
- beta 版本发布后 7 天内出现更高版本 → 该版本永久只做测试；
- beta 版本满 7 天且期间没有更高版本 → channels.stable 指向它；
- stable 只向前移动，不后退。
"""
import argparse
import copy
import datetime
import json
import os
import pathlib
import sys

BASE = pathlib.Path("/root/zfile/ssd/one-kvm")
V1 = BASE / "v1"


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_dt(value):
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def vkey(version):
    core = version.split("-")[0]
    parts = core.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        die(f"invalid version: {version}")
    return tuple(int(p) for p in parts)


def atomic_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    channels_path = V1 / "channels.json"
    releases_path = V1 / "releases.json"
    channels = json.loads(channels_path.read_text(encoding="utf-8"))
    data = json.loads(releases_path.read_text(encoding="utf-8"))
    releases = data.setdefault("releases", [])
    now = datetime.datetime.now(datetime.timezone.utc)
    window = datetime.timedelta(days=args.days)

    betas = sorted(
        [r for r in releases if r.get("channel") == "beta"],
        key=lambda r: vkey(r["version"]),
    )

    # 1) 7 天内被更高版本取代的 beta 永久标记为测试
    changed = False
    for index, release in enumerate(betas):
        if release.get("promoted_at"):
            continue
        for newer in betas[index + 1 :]:
            if vkey(newer["version"]) <= vkey(release["version"]):
                continue
            if parse_dt(newer["published_at"]) < parse_dt(release["published_at"]) + window:
                if release.get("stable_eligible", True):
                    release["stable_eligible"] = False
                    changed = True
                    print(
                        f"mark test-only: {release['version']} "
                        f"(superseded by {newer['version']} within {args.days}d)"
                    )
            break

    # 2) 满 7 天且仍合格的最高版本提升为 stable
    stable_now = channels.get("stable", "0.0.0")
    eligible = []
    for release in betas:
        if release.get("promoted_at"):
            continue
        if not release.get("stable_eligible", True):
            continue
        if now - parse_dt(release["published_at"]) < window:
            continue
        if vkey(release["version"]) <= vkey(stable_now):
            continue
        eligible.append(release)

    if eligible:
        candidate = max(eligible, key=lambda r: vkey(r["version"]))
        version = candidate["version"]
        print(f"promote stable: {stable_now} -> {version}")
        channels["stable"] = version
        candidate["promoted_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        # stable 记录：同一版本复制一份，channel=stable
        if not any(
            r.get("channel") == "stable" and r.get("version") == version for r in releases
        ):
            stable_record = copy.deepcopy(candidate)
            stable_record["channel"] = "stable"
            stable_record["promoted_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            releases.append(stable_record)
        changed = True

    if changed and not args.dry_run:
        atomic_json(releases_path, data)
        atomic_json(channels_path, channels)
        print("updated manifests")
    elif changed:
        print("dry-run: manifests not written")
    else:
        print("no change")

    print("channels:", channels)


if __name__ == "__main__":
    main()
