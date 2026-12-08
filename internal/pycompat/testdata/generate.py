"""Generate byte-parity fixtures with Python 3.11+."""

import json
import math
from pathlib import Path
import random
import struct
import sys


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


json_inputs = [
    "{}",
    "[]",
    ' [null, true, false, {"z": [3, {"b": 2, "a": 1}], "a": {}}] ',
    r'{"é": "café", "中": "🌍", "z": "<>&", "a": "\/\"\\", "🐱": "\uD83C\uDF0D"}',
    canonical("".join(map(chr, range(256)))),
    r'{"\ud800": "\udc00", "�": "\udc00\ud800", "\ue000": "\udbff\udfff", "𐀀": "\ud800\ud800\udc00"}',
    r'{"😀": 0, "\ud83d\ude00": 1, "x": 2, "\u0078": 3, "\ud800": 4, "\uD800": 5}',
    "[0, -0, 0.0, -0.0, 1.0, 1e1, 1e15, 1e16, 1e-4, 1e-5, -1.23e-6]",
    "[9223372036854775808, -999999999999999999999999999999999999, 9007199254740993]",
    "[1.234567890123456789, 1.7976931348623157e308, 4e-324, -2e-324, "
    "2.2250738585072014e-308, 9999999999999999.0, 1.2e100, 1e-400]",
]
rng = random.Random(68)
floats = [
    math.nextafter(boundary, direction)
    for boundary in (1e-4, 1e16, -1e-4, -1e16)
    for direction in (-math.inf, math.inf)
]
while len(floats) < 128:
    bits = rng.getrandbits(64)
    if bits >> 52 & 0x7FF != 0x7FF:
        floats.append(struct.unpack(">d", bits.to_bytes(8, "big"))[0])
json_inputs.append(canonical(floats))

boundaries = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
line_inputs = [
    "",
    "plain",
    "🐱\u0301\ufeff\x00\x1f middle",
    "\n\n",
    "\r\n\r\n",
    "\r\r\n\n\r",
    "\r\u0085\u2028a\u2029",
    boundaries,
    "a" + "b".join(boundaries) + "c",
    "before\r\nafter",
]
line_inputs.extend(f"before{boundary}after{boundary}" for boundary in boundaries)
fixtures = {
    "json": [[source, canonical(json.loads(source))] for source in json_inputs],
    "lines": [
        {"source": source, "want": source.splitlines(keepends=True)} for source in line_inputs
    ],
}
output = json.dumps(fixtures, ensure_ascii=True, indent=2) + "\n"
if sys.argv[1:] == ["--check"]:
    if Path(__file__).with_name("parity.json").read_bytes() != output.encode("ascii"):
        sys.exit("parity.json differs from the Python fixtures")
else:
    Path(__file__).with_name("parity.json").write_bytes(output.encode("ascii"))
