#!/usr/bin/env python3
"""
Safely patch PSP_GAME/INSDIR/0001.BIN and PSP_GAME/USRDIR/0001.md5 in-place
inside a COPY of the original Naruto Shippuden: Ultimate Ninja Impact (ULES-01537) ISO.

If a replacement file is smaller than or equal to the original size, it writes the file
at the original LBA, zeroes the leftover slack space, and updates BOTH the little-endian
and big-endian file size fields in the ISO9660 directory record so no LBA shifts occur.
"""
import shutil
import struct
import sys
from pathlib import Path

ORIG_ISO = Path("Naruto Shippuden - Ultimate Ninja Impact (Europe) (En,Fr,De,Es,It).iso")
OUT_ISO = Path("work/out/Naruto_Impact_PT-BR.iso")
NEW_BIN = Path("work/out/0001.BIN")
NEW_MD5 = Path("work/out/0001.md5")


def find_iso_file_record(f, path_parts):
    """Returns (data_lba, data_size, dir_record_abs_offset)."""
    f.seek(16 * 2048)
    pvd = f.read(2048)
    if pvd[1:6] != b"CD001":
        raise RuntimeError("Not a valid ISO9660 image")
    lba, sz = struct.unpack_from("<I4xI", pvd, 156 + 2)
    rec_off = None
    for part in path_parts:
        f.seek(lba * 2048)
        data = f.read(sz)
        found = None
        i = 0
        while i < len(data):
            rlen = data[i]
            if rlen == 0:
                i = ((i // 2048) + 1) * 2048
                continue
            elba = struct.unpack_from("<I", data, i + 2)[0]
            esz = struct.unpack_from("<I", data, i + 10)[0]
            nlen = data[i + 32]
            name = data[i + 33 : i + 33 + nlen].decode("ascii", "replace")
            if name == part or name.startswith(part + ";"):
                found = (elba, esz, lba * 2048 + i)
                break
            i += rlen
        if found is None:
            raise FileNotFoundError(f"Could not find {part} in ISO")
        lba, sz, rec_off = found
    return lba, sz, rec_off


def main():
    if not ORIG_ISO.exists():
        print(f"Original ISO not found: {ORIG_ISO}", file=sys.stderr)
        sys.exit(1)
    for p in (NEW_BIN, NEW_MD5):
        if not p.exists():
            print(f"Missing rebuilt file: {p}. Run import_workspace.py first.", file=sys.stderr)
            sys.exit(1)

    print(f"Copying {ORIG_ISO} -> {OUT_ISO} ...")
    shutil.copy2(ORIG_ISO, OUT_ISO)

    replacements = [
        (["PSP_GAME", "INSDIR", "0001.BIN"], NEW_BIN),
        (["PSP_GAME", "USRDIR", "0001.md5"], NEW_MD5),
    ]

    with OUT_ISO.open("r+b") as f:
        for parts, src in replacements:
            lba, orig_sz, rec_off = find_iso_file_record(f, parts)
            blob = src.read_bytes()
            if len(blob) > orig_sz:
                raise RuntimeError(
                    f"New {'/'.join(parts)} is larger than original ({len(blob)} > {orig_sz}). "
                    "Full ISO rebuild with mkisofs is required."
                )
            f.seek(lba * 2048)
            f.write(blob)
            if len(blob) < orig_sz:
                f.write(b"\x00" * (orig_sz - len(blob)))
                # Update ISO9660 both-endian Data Length at record offset + 10
                f.seek(rec_off + 10)
                f.write(struct.pack("<I", len(blob)) + struct.pack(">I", len(blob)))
                print(
                    f"Patched {'/'.join(parts)} at LBA {lba} (0x{lba*2048:x}), "
                    f"{len(blob)} bytes (updated ISO9660 size from {orig_sz})"
                )
            else:
                print(f"Patched {'/'.join(parts)} at LBA {lba} (0x{lba*2048:x}), {len(blob)} bytes")

    print(f"Done! Patched ISO written to {OUT_ISO}")


if __name__ == "__main__":
    main()
