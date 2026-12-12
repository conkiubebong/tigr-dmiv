# SPDX-License-Identifier: MIT OR Apache-2.0
import json
import struct
import subprocess
import sys
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

executable = Path(sys.argv[1]).resolve()

def call(*args, cwd):
    return subprocess.run([executable, *args], cwd=cwd, text=True, capture_output=True, check=False)

def box(kind, data):
    return struct.pack(">I4s", 8 + len(data), kind) + data

with TemporaryDirectory(dir=Path.cwd()) as root:
    assert call("--help", cwd=root).returncode == 0
    invalid = call("invalid", cwd=root)
    assert invalid.returncode == 2 and not invalid.stdout
    missing = call("probe", "missing.wav", cwd=root)
    assert missing.returncode == 1 and not missing.stdout, missing
    filename = Path(root) / "ảnh thử.wav"
    with wave.open(str(filename), "wb") as fixture:
        fixture.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        fixture.writeframes(b"\0" * 16)
    result = call("probe", filename.name, cwd=root)
    assert result.returncode == 0 and not result.stderr, result
    expected = {"container": "wave", "size_bytes": 60, "tracks": [
        {"kind": "audio", "timescale": 8000, "duration_ticks": 8}
    ]}
    assert json.loads(result.stdout) == expected
    movie = Path(root) / "phim thử.mp4"
    mdhd = box(b"mdhd", struct.pack(">6I", 0, 0, 0, 90000, 180000, 0))
    hdlr = box(b"hdlr", b"\0" * 8 + b"vide" + b"\0" * 12)
    movie.write_bytes(box(b"ftyp", b"isom" + b"\0" * 4) + box(
        b"moov", box(b"trak", box(b"mdia", mdhd + hdlr))
    ))
    result = call("probe", movie.name, cwd=root)
    assert result.returncode == 0 and not result.stderr, result
    assert json.loads(result.stdout)["tracks"] == [
        {"kind": "video", "timescale": 90000, "duration_ticks": 180000}
    ]
    movie.write_bytes(movie.read_bytes()[:-1])
    malformed = call("probe", movie.name, cwd=root)
    assert malformed.returncode == 1 and not malformed.stdout and malformed.stderr
print("CLI smoke passed")
