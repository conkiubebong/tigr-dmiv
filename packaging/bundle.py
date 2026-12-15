# SPDX-License-Identifier: MIT OR Apache-2.0
"""Build and verify portable DMIV archives from native executables."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    "windows-x64", "linux-x64", "macos-x64", "macos-arm64",
    "android-arm64", "android-armv7",
)
PNG_DEPENDENCIES = ("tigr_image", "tigr_deflate", "tigr_checksums", "tigr_bytesutil")
DOCUMENTS = {
    "README.md": "packaging/PORTABLE.md",
    "LICENSE-MIT": "dmiv/LICENSE-MIT",
    "LICENSE-APACHE": "dmiv/LICENSE-APACHE",
    "TRADEMARKS.md": "dmiv/TRADEMARKS.md",
    "licenses/tigr_jpeg/NOTICE.md": "dmiv/_vendor/README.md",
    "licenses/tigr_jpeg/LICENSE-MIT": "dmiv/_vendor/LICENSE-MIT",
    "licenses/tigr_jpeg/LICENSE-APACHE": "dmiv/_vendor/LICENSE-APACHE",
    "licenses/PNG-DEPENDENCIES.md": "dmiv/_vendor/png/README.md",
    "licenses/tigr_image/GIF.md": "dmiv/_vendor/gif/README.md",
    "licenses/tigr_image/BMP.md": "dmiv/_vendor/bmp/README.md",
    "licenses/tigr_h264/NOTICE.md": "dmiv/_vendor/h264/README.md",
    "licenses/tigr_h264/LICENSE-MIT": "dmiv/_vendor/h264/LICENSE-MIT",
    "licenses/tigr_h264/LICENSE-APACHE": "dmiv/_vendor/h264/LICENSE-APACHE",
    "licenses/tigr-vision/NOTICE.md": "dmiv/_vendor/vision/README.md",
    "licenses/tigr-vision/LICENSE-MIT": "dmiv/_vendor/vision/LICENSE-MIT",
    "licenses/tigr-vision/LICENSE-APACHE": "dmiv/_vendor/vision/LICENSE-APACHE",
    "licenses/tigr_image/TIFF.md": "dmiv/_vendor/tiff/README.md",
    "licenses/tigr_pixels/NOTICE.md": "dmiv/_vendor/pixels/README.md",
    "licenses/tigr_pixels/LICENSE-MIT": "dmiv/_vendor/pixels/LICENSE-MIT",
    "licenses/tigr_pixels/LICENSE-APACHE": "dmiv/_vendor/pixels/LICENSE-APACHE",
    "licenses/tigr_deflate/LICENSE-UPSTREAM": "dmiv/_vendor/png/licenses/tigr_deflate/LICENSE-UPSTREAM",
    **{
        f"licenses/{module}/{license_name}": f"dmiv/_vendor/png/licenses/{module}/{license_name}"
        for module in PNG_DEPENDENCIES
        for license_name in ("LICENSE-MIT", "LICENSE-APACHE")
    },
}


def revision(value):
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise argparse.ArgumentTypeError("expected a full lowercase SHA-1 revision")
    return value


def executable_name(target):
    return "dmiv.exe" if target == "windows-x64" else "dmiv"


def archive_name(source, target):
    extension = "zip" if target == "windows-x64" else "tar.gz"
    return f"dmiv-{source[:12]}-{target}.{extension}"


def identity(source, compiler, target):
    return {
        "source_revision": source,
        "compiler_revision": compiler,
        "target": target,
        "executable": executable_name(target),
    }


def check_executable(data, target):
    if target == "windows-x64":
        pe = int.from_bytes(data[60:64], "little")
        valid = data[:2] == b"MZ" and pe >= 64 and data[pe:pe + 6] == b"PE\0\0\x64\x86"
    elif target.startswith("macos"):
        cpu = 0x01000007 if target == "macos-x64" else 0x0100000C
        valid = data[:4] == b"\xcf\xfa\xed\xfe" and int.from_bytes(data[4:8], "little") == cpu
    else:
        machine = {"linux-x64": 62, "android-arm64": 183, "android-armv7": 40}[target]
        elf_class = 1 if target == "android-armv7" else 2
        valid = data[:6] == b"\x7fELF" + bytes((elf_class, 1))
        valid = valid and int.from_bytes(data[18:20], "little") == machine
    if not valid:
        raise ValueError(f"executable has an unexpected format or CPU for {target}")


def write_archive(path, files, executable):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path, mode="x") as archive:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                mode = 0o755 if name == executable else 0o644
                info.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    else:
        with path.open("xb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
                with tarfile.open(mode="w", fileobj=compressed, format=tarfile.USTAR_FORMAT) as archive:
                    for name, data in sorted(files.items()):
                        info = tarfile.TarInfo(name)
                        info.size = len(data)
                        info.mode = 0o755 if name == executable else 0o644
                        archive.addfile(info, io.BytesIO(data))


def build(binaries, output, source, compiler):
    documents = {name: (ROOT / path).read_bytes() for name, path in DOCUMENTS.items()}
    images = {}
    for target in TARGETS:
        data = (binaries / target / executable_name(target)).read_bytes()
        check_executable(data, target)
        images[target] = data
    output.mkdir(parents=True)
    sums = []
    for target, data in images.items():
        executable = executable_name(target)
        metadata = json.dumps(identity(source, compiler, target), indent=2) + "\n"
        files = {**documents, executable: data, "BUILD.json": metadata.encode("ascii")}
        path = output / archive_name(source, target)
        write_archive(path, files, executable)
        sums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    (output / "SHA256SUMS").write_text("".join(sorted(sums)), encoding="ascii", newline="\n")


def verify_checksums(bundles, source):
    expected = {archive_name(source, target) for target in TARGETS}
    if {path.name for path in bundles.iterdir()} != expected | {"SHA256SUMS"}:
        raise ValueError("unexpected bundle inventory")
    seen = set()
    for line in (bundles / "SHA256SUMS").read_text("ascii").splitlines():
        digest, name = line.split("  ", 1)
        if name not in expected or name in seen:
            raise ValueError(f"unexpected checksum entry {name}")
        if hashlib.sha256((bundles / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"checksum mismatch for {name}")
        seen.add(name)
    if seen != expected:
        raise ValueError("checksum manifest is incomplete")


def read_archive(path, executable):
    expected = {*DOCUMENTS, executable, "BUILD.json"}
    files = {}

    def accept(name, mode, regular):
        required = 0o755 if name == executable else 0o644
        if not regular or name not in expected or name in files or mode != required:
            raise ValueError(f"unexpected archive member {name}")

    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                mode = info.external_attr >> 16
                accept(info.filename, stat.S_IMODE(mode), stat.S_ISREG(mode))
                files[info.filename] = archive.read(info)
    else:
        with tarfile.open(path, mode="r:gz") as archive:
            for info in archive:
                accept(info.name, info.mode, info.isfile())
                with archive.extractfile(info) as file:
                    files[info.name] = file.read()
    if files.keys() != expected:
        raise ValueError("archive is missing required files")
    return files


def unpack(bundles, output, source, compiler, target):
    verify_checksums(bundles, source)
    executable = executable_name(target)
    files = read_archive(bundles / archive_name(source, target), executable)
    if json.loads(files["BUILD.json"]) != identity(source, compiler, target):
        raise ValueError("archive build metadata disagrees with the requested identity")
    check_executable(files[executable], target)
    output.mkdir(parents=True)
    for name, data in files.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755 if name == executable else 0o644)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    pack = actions.add_parser("build")
    pack.add_argument("binaries", type=Path)
    pack.add_argument("output", type=Path)
    check = actions.add_parser("unpack")
    check.add_argument("bundles", type=Path)
    check.add_argument("output", type=Path)
    check.add_argument("target", choices=TARGETS)
    for action in (pack, check):
        action.add_argument("--source", type=revision, required=True)
        action.add_argument("--compiler", type=revision, required=True)
    args = parser.parse_args()
    if args.action == "build":
        build(args.binaries, args.output, args.source, args.compiler)
    else:
        unpack(args.bundles, args.output, args.source, args.compiler, args.target)


if __name__ == "__main__":
    main()
