#!/usr/bin/env python3
"""Build the omaFace greetd login screen from Omarchy's current splash greeter
plus the omaFace patches.

    build-greeter.py --prefix <prefix> <greeter-src-dir> <out-dir>

<greeter-src-dir> holds omaFace's own greeter QML files (FaceAuth.qml and
FaceGlyph.qml). Fails without modifying <out-dir> if any upstream anchor is
missing or ambiguous, so an Omarchy update can never leave a broken greeter.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM = os.environ.get("OMAFACE_GREETER_UPSTREAM", "/usr/share/omarchy/default/splash")
OWN_FILES = ["FaceAuth.qml", "FaceGlyph.qml"]


def load_patches():
    spec = importlib.util.spec_from_file_location("greeter_patches", os.path.join(HERE, "greeter-patches.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def patch_files(files, copy_ui):
    problems = []
    built = {}
    modes = {}
    hashes = {}

    for upstream_rel, target, file_patches, mode in files:
        path = os.path.join(UPSTREAM, upstream_rel)
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            problems.append(f"{upstream_rel}: cannot read upstream ({e.strerror})")
            continue
        hashes[upstream_rel] = sha256(path)
        for i, (old, new) in enumerate(file_patches, 1):
            count = text.count(old)
            if count != 1:
                first = old.strip().splitlines()[0][:70]
                problems.append(f"{upstream_rel} patch {i}: anchor found {count}x: {first!r}")
                continue
            text = text.replace(old, new)
        built[target] = text
        modes[target] = mode

    for name in copy_ui:
        rel = os.path.join("ui", name)
        path = os.path.join(UPSTREAM, rel)
        try:
            with open(path, encoding="utf-8") as f:
                built[rel] = f.read()
        except OSError as e:
            problems.append(f"{rel}: cannot read upstream ({e.strerror})")
            continue
        hashes[rel] = sha256(path)
        modes[rel] = 0o644

    return problems, built, modes, hashes


def main():
    args = sys.argv[1:]
    if len(args) != 4 or args[0] != "--prefix" or not os.path.isabs(args[1]):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    prefix, src, out = args[1].rstrip("/") or "/", args[2], os.path.abspath(args[3])

    gp = load_patches()
    own = {}
    own_text = {}
    problems = []
    for name in OWN_FILES:
        path = os.path.join(src, name)
        if not os.path.isfile(path):
            problems.append(f"missing greeter source file {name}")
            continue
        own[name] = sha256(path)
        with open(path, encoding="utf-8") as f:
            own_text[os.path.join("ui", name)] = f.read()
    if problems:
        print("omaface: greeter build failed, nothing was changed:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    selected = None
    failures = []
    for label, files in gp.FILE_SETS:
        problems, built, modes, hashes = patch_files(files, gp.COPY_UI_FILES)
        if not problems:
            selected = (label, built, modes, hashes)
            break
        failures.append((label, problems))

    if selected is None:
        print("omaface: greeter build failed, nothing was changed:", file=sys.stderr)
        print(f"  no omaFace greeter patch set matches {UPSTREAM}", file=sys.stderr)
        for label, problems in failures:
            print(f"  Omarchy {label} anchors:", file=sys.stderr)
            for p in problems:
                print(f"    - {p}", file=sys.stderr)
        return 1

    label, built, modes, hashes = selected
    for rel, text in own_text.items():
        built[rel] = text
        modes[rel] = 0o644

    parent = os.path.dirname(out) or "."
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".omaface-greeter.", dir=parent)
    try:
        os.chmod(stage, 0o755)
        os.makedirs(os.path.join(stage, "ui"), mode=0o755, exist_ok=True)
        os.chmod(os.path.join(stage, "ui"), 0o755)
        for rel, text in built.items():
            dest = os.path.join(stage, rel)
            rendered = text.replace("@PREFIX@", prefix).replace("@GREETER_DIR@", out)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(rendered)
            os.chmod(dest, modes[rel])
        tools_hashes = {
            "build-greeter.py": sha256(os.path.join(HERE, "build-greeter.py")),
            "greeter-patches.py": sha256(os.path.join(HERE, "greeter-patches.py")),
        }
        upstream_path = os.path.join(stage, "upstream.json")
        with open(upstream_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "upstream": UPSTREAM,
                    "sha256": hashes,
                    "source": os.path.abspath(src),
                    "own": own,
                    "tools_dir": HERE,
                    "tools": tools_hashes,
                },
                f,
                indent=2,
                sort_keys=True,
            )
            f.write("\n")
        os.chmod(upstream_path, 0o644)

        old_backup = None
        if os.path.exists(out):
            old_backup = out + ".old." + str(os.getpid())
            os.rename(out, old_backup)
        try:
            os.rename(stage, out)
        except BaseException:
            if old_backup and os.path.exists(old_backup):
                os.rename(old_backup, out)
            raise
        if old_backup and os.path.exists(old_backup):
            shutil.rmtree(old_backup, ignore_errors=True)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise

    print(f"omaface: greeter built in {out} (Omarchy {label} greetd)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
