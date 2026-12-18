"""Check ownership failures as a consumer of the locked rhift_window package."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib


def source_plan(window, root):
    # Use the package's actual locked path dependencies, without invoking a linker.
    lock = tomllib.loads((window / "agni.lock").read_text(encoding="utf-8"))
    packages = lock["packages"]
    names = {pkg["id"]: pkg["name"] for pkg in packages}

    def package(name, version, path, entry, source, deps):
        refs = ", ".join(f'{key} = "{target}"' for key, target in deps.items())
        return (
            f'[[packages]]\nid = "{name}"\nname = "{name}"\nversion = "{version}"\n'
            f'root = {json.dumps(path.as_posix(), ensure_ascii=False)}\nsource_root = "{source}"\n'
            f'entry = "{entry}"\ndependencies = {{ {refs} }}\n'
        )

    plan = 'schema_version = 2\nentry_package = "fixture"\nprofiles = ["dev"]\n'
    plan += package("fixture", "0.1.0", root, "main.agni", ".",
                    {"rhift": "rhift", "rhift_window": "rhift_window"})
    for pkg in packages:
        path = (window / pkg["path"]).resolve()
        entry = tomllib.loads((path / "agni.toml").read_text(encoding="utf-8"))["package"]["entry"]
        deps = {key: names[value] for key, value in pkg["dependencies"].items()}
        plan += package(pkg["name"], pkg["version"], path, entry, "src", deps)
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agni", default="agni")
    args = parser.parse_args()
    window = Path(__file__).resolve().parents[1]
    fixtures = sorted((window / "tests/reject").glob("*.agni"))
    if not fixtures:
        raise SystemExit("No window rejection tests found")
    with tempfile.TemporaryDirectory(prefix="rhift-window-") as tmp:
        root = Path(tmp)
        entry = root / "main.agni"
        plan = root / "source-plan.toml"
        plan.write_text(source_plan(window, root), encoding="utf-8")
        for fixture in fixtures:
            source = fixture.read_text(encoding="utf-8")
            match = re.fullmatch(r"// expect-error: (E\d{4})", source.splitlines()[0])
            if not match:
                raise SystemExit(f"{fixture.name}: missing expected code")
            entry.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [args.agni, "check", "--source-plan", str(plan), str(entry)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            codes = set(re.findall(r":\s*error(?:\s+|\[)(E\d{4})(?:\]|:)", result.stdout))
            if result.returncode != 1 or codes != {match[1]}:
                raise SystemExit(f"{fixture.name}: expected only {match[1]}\n{result.stdout}")
            print(f"{fixture.name} rejected with {match[1]}")


if __name__ == "__main__":
    main()
