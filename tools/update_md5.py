#!/usr/bin/env python3
"""Recompute or verify a PSP_GAME/USRDIR/000x.md5 table against a decrypted 000x.dec.bin."""
import hashlib
import struct
import sys
from pathlib import Path

EMPTY_MD5 = hashlib.md5(b"").digest()


def compute_md5_table(dec_bytes: bytes, total_slots: int) -> bytes:
    out = bytearray()
    for i in range(total_slots):
        if i * 16 + 16 > len(dec_bytes):
            out.extend(EMPTY_MD5)
            continue
        sec, csz, flags, usz = struct.unpack_from("<4I", dec_bytes, i * 16)
        if sec == 0 and csz == 0:
            out.extend(EMPTY_MD5)
        else:
            off = sec * 0x800
            out.extend(hashlib.md5(dec_bytes[off : off + csz]).digest())
    return bytes(out)


def main():
    if len(sys.argv) < 3:
        print(f"Usage: {sys.argv[0]} <000x.dec.bin> <000x.md5> [--verify]")
        sys.exit(1)
    dec_path = Path(sys.argv[1])
    md5_path = Path(sys.argv[2])
    verify = "--verify" in sys.argv

    dec = dec_path.read_bytes()
    if verify:
        orig = md5_path.read_bytes()
        slots = len(orig) // 16
        calc = compute_md5_table(dec, slots)
        mismatches = sum(1 for i in range(slots) if orig[i*16:(i+1)*16] != calc[i*16:(i+1)*16])
        print(f"Verified {slots} MD5 slots: {slots - mismatches}/{slots} exact matches ({mismatches} mismatches)")
        sys.exit(0 if mismatches == 0 else 2)
    else:
        slots = (md5_path.stat().st_size // 16) if md5_path.exists() else 512
        calc = compute_md5_table(dec, slots)
        md5_path.write_bytes(calc)
        print(f"Wrote {len(calc)} bytes ({slots} slots) -> {md5_path}")


if __name__ == "__main__":
    main()
