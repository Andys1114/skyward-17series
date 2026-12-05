"""Repack a ramdisk-only Android boot v4 image using its original AVB template."""

import argparse
import hashlib
import struct
from pathlib import Path

PAGE = 4096
HEADER = 1584
PARTITION = 104857600
VBMETA = 512
DESCRIPTOR = 256
DIGEST = DESCRIPTOR + 140


def wrap(base, ramdisk):
    kernel, old_size, _, header_size = struct.unpack_from("<IIII", base, 8)
    version, = struct.unpack_from("<I", base, 40)
    if len(base) != PARTITION or base[:8] != b"ANDROID!" or (kernel, header_size, version) != (0, HEADER, 4):
        raise ValueError("expected a 100 MiB ramdisk-only boot v4 image")
    offset = PAGE + (old_size + PAGE - 1) // PAGE * PAGE
    vb = bytearray(base[offset:offset + VBMETA])
    footer = bytearray(base[-64:])
    if (vb[:4] != b"AVB0" or footer[:4] != b"AVBf"
            or struct.unpack_from(">QQQ", footer, 12) != (offset, offset, VBMETA)
            or struct.unpack_from(">I", vb, 28)[0] != 0
            or struct.unpack_from(">QQQ", vb, DESCRIPTOR) != (2, 192, offset)
            or vb[DIGEST:DIGEST + 32] != hashlib.sha256(base[:offset]).digest()):
        raise ValueError("unsupported or damaged recovery AVB template")

    header = bytearray(base[:HEADER])
    struct.pack_into("<I", header, 12, len(ramdisk))
    struct.pack_into("<I", header, 1580, 0)  # boot signature size
    raw = header + bytes(PAGE - HEADER) + ramdisk + bytes(-len(ramdisk) % PAGE)
    size = len(raw)
    padding = PARTITION - size - VBMETA - len(footer)
    if padding < 0:
        raise ValueError("ramdisk exceeds the recovery partition")
    struct.pack_into(">Q", vb, DESCRIPTOR + 16, size)
    vb[DIGEST:DIGEST + 32] = hashlib.sha256(raw).digest()
    struct.pack_into(">QQQ", footer, 12, size, size, VBMETA)
    return raw + vb + bytes(padding) + footer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("orig.img"))
    parser.add_argument("ramdisk", help="compressed ramdisk path, or selftest")
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    base = args.base.read_bytes()
    if args.ramdisk == "selftest":
        size, = struct.unpack_from("<I", base, 12)
        if wrap(base, base[PAGE:PAGE + size]) != base:
            parser.exit(1, "base image did not round-trip\n")
        print("base image verified")
    else:
        if args.output is None:
            parser.error("an output image path is required")
        image = wrap(base, Path(args.ramdisk).read_bytes())
        args.output.write_bytes(image)
        print("写出", args.output, len(image))
