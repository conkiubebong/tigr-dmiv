# SPDX-License-Identifier: MIT OR Apache-2.0
"""Check named Android screenshot matches and the annotated PPM output."""

import argparse
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from image_find_smoke import execute, png


def rgba(values):
    return b"".join(bytes((v, v, v, 255)) for v in values)


def verify(dmiv, directory):
    screen, template, alternate, annotated = (directory / f for f in ("màn.png", "mẫu.png", "khác.png", "đánh dấu.ppm"))
    width, height = 61, 31
    tw, th = 11, 9
    random = Random(23221)
    scene = bytearray(random.randrange(256) for _ in range(width * height))
    pattern = bytes(random.randrange(10, 110) for _ in range(tw * th))
    pattern_b = bytes(random.randrange(10, 110) for _ in range(tw * th))
    template.write_bytes(png(tw, th, rgba(pattern)))
    alternate.write_bytes(png(tw, th, rgba(pattern_b)))
    for value, (x, y) in ((pattern, (6, 11)), (pattern, (36, 20)), (pattern_b, (29, 7))):
        for row in range(th):
            at = (y + row) * width + x
            segment = value[row * tw:(row + 1) * tw]
            scene[at:at + tw] = bytes(2 * i + 3 for i in segment)
    screen.write_bytes(png(width, height, rgba(scene)))
    name = 'OK" test'
    arguments = ["image-match", screen, "--template", name, template, alternate, "--threshold", "0.90"]
    baseline = json.loads(execute(dmiv, *arguments, "--draw", annotated))
    assert [(hit["name"], hit["x"], hit["y"]) for hit in baseline] == [(name, 6, 11), (name, 36, 20), (alternate.name, 29, 7)]
    assert all(hit["confidence"] == 1 for hit in baseline)
    assert baseline[0]["center"] == [11, 15] and baseline[0]["box"] == [6, 11, 17, 20]
    assert json.loads(execute(dmiv, *arguments, "--best")) == [baseline[0], baseline[2]]
    assert json.loads(execute(dmiv, *arguments, "--roi", 35, 20, 15, 10)) == [baseline[1]]
    assert json.loads(execute(dmiv, *arguments, "--roi", 0, 0, 5, 5)) == []
    for flags in (("--threshold", "1.01"), ("--nms", "-0.1"), ("--best", "--best"), ("--roi", 0, 0, -1, 3)):
        assert not execute(dmiv, "image-match", screen, template, *flags, code=1)
    execute(dmiv, *arguments, "--draw", annotated, code=1)
    header = f"P6\n{width} {height}\n255\n".encode()
    raw = annotated.read_bytes()
    assert raw.startswith(header) and len(raw) == len(header) + width * height * 3
    buffer = raw[len(header):]
    border = (11 * width + 6) * 3
    center = (15 * width + 11) * 3
    assert buffer[border:border + 3] == b"\0\xff\0"
    assert buffer[center:center + 3] == b"\xff\0\0"
    # RGB bytes outside every box, label and center are copied unmodified.
    assert buffer[:3] == bytes((scene[0],) * 3)

    # Both replicas are near matches. The later, cleaner replica must win
    # even when the earlier window supplies the first high search score.
    scene[11 * width + 6] += 11
    scene[20 * width + 36] += 4
    screen.write_bytes(png(width, height, rgba(scene)))
    best = json.loads(execute(dmiv, "image-match", screen, template, "--best"))
    assert len(best) == 1 and (best[0]["x"], best[0]["y"]) == (36, 20)
    assert best[0]["confidence"] >= 0.9997
    all_hits = json.loads(execute(dmiv, "image-match", screen, template, "--threshold", "0.9997"))
    assert [(hit["x"], hit["y"]) for hit in all_hits] == [(36, 20), (6, 11)]



def verify_noisy_match(dmiv, directory):
    screen, template = directory / "noisy.png", directory / "needle.png"
    width, height, tw, th = 74, 62, 19, 21
    random = Random(13169)
    scene = bytearray(random.randrange(256) for _ in range(width * height))
    pattern = bytes(random.randrange(256) for _ in range(tw * th))
    noise = [random.randint(-5, 5) for _ in pattern]
    for x, y, extra in ((3, 2, 2), (47, 35, 0), (6, 35, 0)):
        for row in range(th):
            start = (y + row) * width + x
            here = row * tw
            scene[start:start + tw] = bytes(
                max(0, min(255, pattern[i] + noise[i] + random.randint(-extra, extra)))
                for i in range(here, here + tw)
            )
    screen.write_bytes(png(width, height, rgba(scene)))
    template.write_bytes(png(tw, th, rgba(pattern)))
    command = ("image-match", screen, template, "--best")
    hits = json.loads(execute(dmiv, *command))
    assert len(hits) == 1 and (hits[0]["x"], hits[0]["y"]) == (6, 35), hits
    assert 0.998 <= hits[0]["confidence"] < 1
    assert json.loads(execute(dmiv, *command, "--threshold", "1")) == []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmiv", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="So khớp ảnh ") as directory:
        verify(args.dmiv.resolve(), Path(directory))
        verify_noisy_match(args.dmiv.resolve(), Path(directory))
    print("PASS multiple templates, best/all, NMS, ROI, noise, named results and drawn overlay")
