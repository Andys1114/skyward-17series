#!/usr/bin/env python3
"""Replace the Recovery executable in the original 17-series release image."""

import argparse
import ctypes
import errno
import hashlib
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


BASE_SHA256 = "2548ac526625f48f90927b18de6dc4aab1ec04ace155ecccc0d7f40286f261cd"
PAGE_SIZE = 4096
PARTITION_SIZE = 100 * 1024 * 1024
BLOCK_SIZE = 8 * 1024 * 1024
LZ4_MAGIC = bytes.fromhex("02214c18")
RECOVERY = b"system/bin/recovery"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def aligned(length, alignment):
    return (length + alignment - 1) // alignment * alignment


def ramdisk(image):
    require(len(image) == PARTITION_SIZE and image[:8] == b"ANDROID!", "expected a 100 MiB Android recovery image")
    kernel, size, _, header_size = struct.unpack_from("<IIII", image, 8)
    version, = struct.unpack_from("<I", image, 40)
    require((kernel, header_size, version) == (0, 1584, 4), "expected a ramdisk-only boot v4 image")
    magic, major, minor, raw_size, vbmeta_offset, vbmeta_size = struct.unpack_from(">4sIIQQQ", image, len(image) - 64)
    require((magic, major, minor, vbmeta_size) == (b"AVBf", 1, 0, 512), "unexpected AVB footer")
    require(raw_size == vbmeta_offset == aligned(PAGE_SIZE + size, PAGE_SIZE), "AVB footer and boot header disagree")
    require(vbmeta_offset + vbmeta_size <= len(image) - 64, "vbmeta runs past the footer")
    avb, _, _, auth_size, aux_size, algorithm = struct.unpack_from(">4sIIQQI", image, vbmeta_offset)
    require((avb, auth_size, aux_size, algorithm) == (b"AVB0", 0, 256, 0), "unexpected vbmeta layout")
    descriptor = vbmeta_offset + 256
    tag, length, covered_size = struct.unpack_from(">QQQ", image, descriptor)
    require((tag, length, covered_size) == (2, 192, raw_size), "unexpected recovery hash descriptor")
    require(hashlib.sha256(image[:raw_size]).digest() == image[descriptor + 140:descriptor + 172], "incorrect recovery digest")
    return image[PAGE_SIZE:PAGE_SIZE + size]


class LegacyLz4:
    def __init__(self):
        self.lib = ctypes.CDLL("liblz4.so.1")
        self.lib.LZ4_compressBound.argtypes = [ctypes.c_int]
        self.lib.LZ4_compressBound.restype = ctypes.c_int
        self.lib.LZ4_decompress_safe.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self.lib.LZ4_decompress_safe.restype = ctypes.c_int
        self.lib.LZ4_compress_HC.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        self.lib.LZ4_compress_HC.restype = ctypes.c_int

    def decode(self, stream):
        require(stream.startswith(LZ4_MAGIC), "expected LZ4 legacy ramdisk")
        data = bytearray()
        offset = len(LZ4_MAGIC)
        buffer = ctypes.create_string_buffer(BLOCK_SIZE)
        while offset < len(stream):
            require(offset + 4 <= len(stream), "truncated LZ4 block header")
            size, = struct.unpack_from("<I", stream, offset)
            offset += 4
            if size == 0 and offset == len(stream):
                break
            require(0 < size <= len(stream) - offset, "truncated LZ4 block")
            written = self.lib.LZ4_decompress_safe(stream[offset:offset + size], buffer, size, len(buffer))
            require(written > 0, "invalid LZ4 block")
            data.extend(buffer[:written])
            offset += size
        return bytes(data)

    def encode(self, data):
        stream = bytearray(LZ4_MAGIC)
        buffer = ctypes.create_string_buffer(self.lib.LZ4_compressBound(BLOCK_SIZE))
        for offset in range(0, len(data), BLOCK_SIZE):
            block = data[offset:offset + BLOCK_SIZE]
            size = self.lib.LZ4_compress_HC(block, buffer, len(block), len(buffer), 12)
            require(size > 0, "could not compress LZ4 block")
            stream.extend(struct.pack("<I", size))
            stream.extend(buffer[:size])
        return bytes(stream)


def entries(archive):
    offset = 0
    while offset < len(archive):
        require(archive[offset:offset + 6] == b"070701", "expected a newc ramdisk")
        size = int(archive[offset + 54:offset + 62], 16)
        name_size = int(archive[offset + 94:offset + 102], 16)
        name_end = offset + 110 + name_size
        require(name_size > 0 and archive[name_end - 1:name_end] == b"\x00", "invalid newc filename")
        name = archive[offset + 110:name_end - 1].removeprefix(b"./")
        data_start = aligned(name_end, 4)
        data_end = data_start + size
        end = aligned(data_end, 4)
        require(end <= len(archive), "truncated newc entry")
        if name == b"TRAILER!!!":
            return
        yield name, offset, data_start, data_end, end
        offset = end
    raise ValueError("missing newc trailer")


def replace_recovery(archive, binary):
    found = None
    byron = False
    for name, offset, start, end, next_entry in entries(archive):
        if name == RECOVERY:
            require(found is None, "duplicate recovery executable")
            found = offset, start, next_entry
        elif name == b"skyward/device-byron.toml":
            byron = b'codename = "byron"' in archive[start:end]
    require(found is not None and byron, "base image does not contain the Recovery executable and byron configuration")
    offset, start, end = found
    # GNU cpio writes these size fields with uppercase hex digits.
    header = archive[offset:offset + 54] + f"{len(binary):08X}".encode() + archive[offset + 62:start]
    padding = b"\x00" * (aligned(len(binary), 4) - len(binary))
    return archive[:offset] + header + binary + padding + archive[end:]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(image, output, version):
    output.mkdir(parents=True, exist_ok=True)
    final = output / version
    name = f"skyward-v{version}-byron-personal"
    with tempfile.TemporaryDirectory(prefix=f".{version}-", dir=output) as tmp:
        stage = Path(tmp)
        img_path = stage / f"{name}.img"
        zip_path = stage / f"{name}.zip"
        img_path.write_bytes(image)
        member = zipfile.ZipInfo(img_path.name)
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.writestr(member, image, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(zip_path) as archive:
            require(archive.read(img_path.name) == image, "ZIP image did not round-trip")

        checksums = {path.name: digest(path) for path in (img_path, zip_path)}
        require(checksums[img_path.name] == hashlib.sha256(image).hexdigest(), "IMG did not round-trip")
        manifest = "".join(f"{checksum}  {filename}\n" for filename, checksum in checksums.items())
        (stage / "SHA256SUMS").write_text(manifest, encoding="utf-8")

        # Rename within the same filesystem after both artifacts have passed
        # verification. An existing publication has a non-empty directory.
        try:
            stage.rename(final)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            require(
                final.is_dir() and not final.is_symlink()
                and {path.name for path in final.iterdir()} == {*checksums, "SHA256SUMS"}
                and (final / "SHA256SUMS").read_text(encoding="utf-8") == manifest
                and all(digest(final / filename) == checksum for filename, checksum in checksums.items()),
                f"published artifacts differ in {final}; use a new version or build directory",
            )

    print(f"Published artifacts in {final}")
    print(manifest, end="")


def pack(base_zip, executable, output, version):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-byron\.[0-9]+", version) is not None, "expected a byron personal version")
    require(digest(base_zip) == BASE_SHA256, "unexpected base ZIP hash")
    with zipfile.ZipFile(base_zip) as archive:
        name, = archive.namelist()
        require(name.endswith(".img") and archive.getinfo(name).file_size == PARTITION_SIZE, "expected one recovery IMG")
        base = archive.read(name)
    binary = executable.read_bytes()
    require(binary[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", binary, 18)[0] == 183, "expected an AArch64 ELF")
    require(version.encode() in binary, "Recovery executable does not contain the requested version")

    lz4 = LegacyLz4()
    original = lz4.decode(ramdisk(base))
    changed = replace_recovery(original, binary)
    wrap = Path(__file__).resolve().with_name("avbwrap.py")
    with tempfile.TemporaryDirectory(prefix="skyward-pack-") as tmp:
        work = Path(tmp)
        (work / "orig.img").write_bytes(base)
        (work / "ramdisk.lz4").write_bytes(lz4.encode(changed))
        subprocess.run([sys.executable, str(wrap), "ramdisk.lz4", "recovery.img"], cwd=work, check=True)
        image = (work / "recovery.img").read_bytes()

    unpacked = lz4.decode(ramdisk(image))
    require(unpacked == changed, "ramdisk did not survive repack")
    old_binary, = (original[start:end] for name, _, start, end, _ in entries(original) if name == RECOVERY)
    require(replace_recovery(unpacked, old_binary) == original, "another ramdisk entry changed")

    publish(image, output, version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_zip", type=Path)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("version")
    arguments = parser.parse_args()
    pack(arguments.base_zip, arguments.executable, arguments.output, arguments.version)
