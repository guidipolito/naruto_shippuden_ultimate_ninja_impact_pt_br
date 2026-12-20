#!/usr/bin/env python3
"""Extract all CDL! text blocks and UTF-8 BOM strings from unpacked 0001.BIN into JSON."""
import glob
import json
import os
import struct
from pathlib import Path

UNPACKED_DIR = Path("work/decrypted/0001_unpacked/unpacked")
OUT_DIR = Path("work/translation")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def parse_cdl_subblock(sb: bytes):
    if len(sb) < 0x20:
        return None
    cnt = struct.unpack_from("<I", sb, 0)[0]
    if cnt != 3:
        return None
    o0, s0, o1, s1, o2, s2 = struct.unpack_from("<6I", sb, 4)
    if o2 + s2 > len(sb) or s2 < 20:
        return None
    c2 = sb[o2 : o2 + s2]
    if b"CDL!" not in c2:
        return None
    nstr = struct.unpack_from("<I", c2, 0)[0]
    if nstr == 0 or nstr > 10000 or 4 + (nstr + 1) * 4 > len(c2):
        return None
    offs = struct.unpack_from(f"<{nstr}I", c2, 4)
    cdl_off = struct.unpack_from("<I", c2, 4 + nstr * 4)[0]
    if cdl_off + 16 > len(c2) or c2[cdl_off : cdl_off + 4] != b"CDL!":
        return None
    ccnt = struct.unpack_from("<I", c2, cdl_off + 4)[0]
    chars_end = cdl_off + 16 + ccnt * 2
    if chars_end > len(c2):
        return None
    chars = c2[cdl_off + 16 : chars_end].decode("utf-16le", "replace")
    strings = []
    for si in range(nstr):
        start = offs[si]
        end = offs[si + 1] if si + 1 < nstr else cdl_off
        if start < 0 or end > cdl_off or end < start:
            return None
        toks = struct.unpack_from(f"<{(end - start) // 2}H", c2, start)
        out = []
        for t in toks:
            if t == 0x8000:
                break
            elif t == 0x8037:
                out.append(" ")
            elif t == 0x8038:
                out.append("\n")
            elif t & 0x8000:
                out.append(f"<{t:04x}>")
            elif t < len(chars):
                out.append(chars[t])
            else:
                out.append(f"<{t:04x}>")
        strings.append("".join(out))
    return {
        "nstr": nstr,
        "char_count": ccnt,
        "chars": chars,
        "strings": strings,
    }


def extract_utf8_bom_strings(data: bytes):
    """Find null-terminated UTF-8 BOM (\xef\xbb\xbf) strings with offsets."""
    results = []
    pos = 0
    while True:
        idx = data.find(b"\xef\xbb\xbf", pos)
        if idx == -1:
            break
        end = data.find(b"\x00", idx + 3)
        if end == -1:
            end = len(data)
        try:
            text = data[idx + 3 : end].decode("utf-8")
            results.append({"offset": idx, "max_bytes": end - (idx + 3), "en": text, "pt_br": ""})
        except UnicodeDecodeError:
            pass
        pos = end + 1
    return results


def main():
    files = sorted(
        UNPACKED_DIR.glob("*/*.bin"),
        key=lambda p: int(p.name.split("_")[0]),
    )
    cdl_export = {}
    utf8_export = {}
    total_blocks = 0
    total_strings = 0

    for f in files:
        data = f.read_bytes()
        fidx = int(f.name.split("_")[0])
        rel = str(f.relative_to(UNPACKED_DIR))

        # Check UTF-8 BOM strings (e.g. 469, 470, 471, 488)
        bom_strs = extract_utf8_bom_strings(data)
        if bom_strs:
            utf8_export[rel] = bom_strs

        # Check CDL! sub-blocks
        if b"CDL!" not in data or len(data) < 32:
            continue
        first_off = struct.unpack_from("<I", data, 8)[0]
        if first_off == 0 or first_off % 16 != 0 or first_off > len(data):
            continue
        blocks = []
        for i in range(0, first_off, 16):
            eid, sz, off, extra = struct.unpack_from("<4I", data, i)
            if off + sz > len(data) or sz < 32:
                continue
            sb = data[off : off + sz]
            if b"CDL!" not in sb:
                continue
            parsed = parse_cdl_subblock(sb)
            if parsed:
                blocks.append({
                    "sub_id": eid,
                    "offset": off,
                    "size": sz,
                    "chars": parsed["chars"],
                    "entries": [
                        {"id": si, "en": s, "pt_br": ""}
                        for si, s in enumerate(parsed["strings"])
                    ],
                })
                total_blocks += 1
                total_strings += len(parsed["strings"])
        if blocks:
            cdl_export[rel] = {"file_index": fidx, "blocks": blocks}

    (OUT_DIR / "cdl_en.json").write_text(
        json.dumps(cdl_export, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "utf8_bom_en.json").write_text(
        json.dumps(utf8_export, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Extracted {total_blocks} CDL! blocks ({total_strings} strings) from {len(cdl_export)} files -> work/translation/cdl_en.json")
    print(f"Extracted {sum(len(v) for v in utf8_export.values())} UTF-8 BOM strings from {len(utf8_export)} files -> work/translation/utf8_bom_en.json")


if __name__ == "__main__":
    main()
