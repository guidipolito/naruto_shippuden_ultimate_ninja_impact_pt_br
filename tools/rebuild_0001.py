#!/usr/bin/env python3
"""
Rebuild PSP_GAME/INSDIR/0001.BIN + PSP_GAME/USRDIR/0001.md5 from PT-BR translation JSON files.

Pipeline:
  1. Loads unmodified decrypted 0001.dec.bin as baseline.
  2. For each file that has at least one non-empty `pt_br` translation in:
       - work/translation/utf8_bom_en.json (UTF-8 BOM strings)
       - work/translation/cdl_en.json      (CDL! indexed text sub-blocks)
     decompresses the original entry, applies translations, re-compresses with Racjin LZ.
  3. Rebuilds 0001.dec.bin with valid 0x800-sector alignment and updated 16-byte archive table.
  4. Recomputes work/out/0001.md5 (512 x 16-byte MD5s).
  5. Re-encrypts work/out/0001.BIN with pgd_encrypt (valid PGD header + block MAC table).
  6. Verifies the output by decrypting it and checking 512/512 MD5 matches.
"""
import json
import re
import struct
import subprocess
import tempfile
import unicodedata
from pathlib import Path

BASE_DEC = Path("work/decrypted/0001.dec.bin")
BASE_PGD = Path("work/extracted/PSP_GAME/INSDIR/0001.BIN")
CODEC = Path("work/tools/racjin_codec")
PGD_ENC = Path("work/tools/pgd_encrypt")
PGD_DEC = Path("work/tools/pgd_tool")
MD5_TOOL = Path("work/tools/update_md5.py")

CDL_JSON = Path("work/translation/cdl_en.json")
BOM_JSON = Path("work/translation/utf8_bom_en.json")
OUT_DIR = Path("work/out")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def encode_cdl_string(text: str, char_to_idx: dict, warnings: list) -> bytes:
    """Encode a string into u16 CDL! tokens, preserving <XXXX> control codes."""
    out = bytearray()
    i = 0
    while i < len(text):
        m = re.match(r"<([0-9a-fA-F]{4})>", text[i:])
        if m:
            tok = int(m.group(1), 16)
            out.extend(struct.pack("<H", tok))
            i += 6
            continue
        ch = text[i]
        if ch == " ":
            out.extend(struct.pack("<H", 0x8037))
        elif ch == "\n":
            out.extend(struct.pack("<H", 0x8038))
        elif ch in char_to_idx:
            out.extend(struct.pack("<H", char_to_idx[ch]))
        else:
            # Safe fallback: strip diacritic if glyph isn't yet in this sub-block's 4bpp atlas
            decomposed = unicodedata.normalize("NFD", ch)
            base = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
            if base and base[0] in char_to_idx:
                warnings.append(f"'{ch}' -> '{base[0]}' (glyph missing in local CDL atlas)")
                out.extend(struct.pack("<H", char_to_idx[base[0]]))
            elif base and base[0].lower() in char_to_idx:
                warnings.append(f"'{ch}' -> '{base[0].lower()}' (glyph missing in local CDL atlas)")
                out.extend(struct.pack("<H", char_to_idx[base[0].lower()]))
            else:
                warnings.append(f"dropped '{ch}' (no glyph in local CDL atlas)")
        i += 1
    out.extend(struct.pack("<H", 0x8000))
    return bytes(out)


def patch_cdl_subblock(sb: bytes, entries_by_id: dict, warnings: list) -> bytes:
    cnt = struct.unpack_from("<I", sb, 0)[0]
    if cnt != 3:
        return sb
    o0, s0, o1, s1, o2, s2 = struct.unpack_from("<6I", sb, 4)
    c2 = sb[o2 : o2 + s2]
    nstr = struct.unpack_from("<I", c2, 0)[0]
    offs = struct.unpack_from(f"<{nstr}I", c2, 4)
    cdl_off = struct.unpack_from("<I", c2, 4 + nstr * 4)[0]
    ccnt = struct.unpack_from("<I", c2, cdl_off + 4)[0]
    cdl_tail = c2[cdl_off:]
    chars = c2[cdl_off + 16 : cdl_off + 16 + ccnt * 2].decode("utf-16le", "replace")
    char_to_idx = {ch: idx for idx, ch in enumerate(chars)}

    # Rebuild Chunk 2 strings
    header_size = 4 + (nstr + 1) * 4
    str_blob = bytearray()
    new_offs = []
    for si in range(nstr):
        new_offs.append(header_size + len(str_blob))
        if si in entries_by_id and entries_by_id[si]:
            encoded = encode_cdl_string(entries_by_id[si], char_to_idx, warnings)
        else:
            start = offs[si]
            end = offs[si + 1] if si + 1 < nstr else cdl_off
            encoded = c2[start:end]
        str_blob.extend(encoded)

    # Align CDL! block to 16 bytes
    pad = (16 - ((header_size + len(str_blob)) % 16)) % 16
    str_blob.extend(b"\x00" * pad)
    new_cdl_off = header_size + len(str_blob)

    new_c2 = bytearray()
    new_c2.extend(struct.pack("<I", nstr))
    for o in new_offs:
        new_c2.extend(struct.pack("<I", o))
    new_c2.extend(struct.pack("<I", new_cdl_off))
    new_c2.extend(str_blob)
    new_c2.extend(cdl_tail)
    # Pad total sub-block to 16-byte alignment
    sb_pad = (16 - ((o2 + len(new_c2)) % 16)) % 16
    new_c2.extend(b"\x00" * sb_pad)

    new_sb = bytearray()
    new_sb.extend(struct.pack("<7I", 3, o0, s0, o1, s1, o2, len(new_c2)))
    new_sb.extend(b"\x00" * (o0 - len(new_sb)))
    new_sb.extend(sb[o0 : o0 + s0])
    new_sb.extend(b"\x00" * (o1 - len(new_sb)))
    new_sb.extend(sb[o1 : o1 + s1])
    new_sb.extend(b"\x00" * (o2 - len(new_sb)))
    new_sb.extend(new_c2)
    return bytes(new_sb)


def patch_cdl_file(raw_file: bytes, block_specs: list, warnings: list) -> bytes:
    """Rebuild a sub-archive containing patched CDL! sub-blocks."""
    first_off = struct.unpack_from("<I", raw_file, 8)[0]
    n_sub = first_off // 16
    sub_map = {}
    for b in block_specs:
        entries = {e["id"]: e["pt_br"] for e in b["entries"] if e.get("pt_br")}
        if entries:
            sub_map[b["sub_id"]] = entries
    if not sub_map:
        return raw_file

    header = bytearray()
    body = bytearray()
    cur_off = first_off
    for i in range(n_sub):
        eid, sz, off, extra = struct.unpack_from("<4I", raw_file, i * 16)
        sb = raw_file[off : off + sz]
        if eid in sub_map:
            sb = patch_cdl_subblock(sb, sub_map[eid], warnings)
        header.extend(struct.pack("<4I", eid, len(sb), cur_off, extra))
        body.extend(sb)
        cur_off += len(sb)
    return bytes(header) + bytes(body)


def patch_bom_file(raw_file: bytes, items: list, warnings: list) -> bytes:
    data = bytearray(raw_file)
    for item in items:
        pt = item.get("pt_br", "")
        if not pt:
            continue
        off = item["offset"]
        max_b = item["max_bytes"]
        enc = pt.encode("utf-8")
        if len(enc) > max_b:
            warnings.append(f"BOM @0x{off:x} truncated ({len(enc)} > {max_b} B): {pt[:30]!r}")
            enc = enc[:max_b]
        data[off + 3 : off + 3 + max_b] = enc + b"\x00" * (max_b - len(enc))
    return bytes(data)


def main():
    dec = BASE_DEC.read_bytes()
    table_end = 503 * 16
    entries = [list(struct.unpack_from("<4I", dec, i * 16)) for i in range(503)]

    cdl_data = json.loads(CDL_JSON.read_text(encoding="utf-8")) if CDL_JSON.exists() else {}
    bom_data = json.loads(BOM_JSON.read_text(encoding="utf-8")) if BOM_JSON.exists() else {}

    # Collect modified file indices
    mods_cdl = {}
    for rel, info in cdl_data.items():
        if any(e.get("pt_br") for b in info["blocks"] for e in b["entries"]):
            mods_cdl[info["file_index"]] = info["blocks"]

    mods_bom = {}
    for rel, items in bom_data.items():
        if any(it.get("pt_br") for it in items):
            fidx = int(Path(rel).name.split("_")[0])
            mods_bom[fidx] = items

    modified_indices = sorted(set(mods_cdl) | set(mods_bom))
    print(f"Modified entries to repack: {len(modified_indices)} ({modified_indices[:20]})")

    warnings = []
    # Rebuild archive linearly with 0x800 sector alignment
    first_data_sec = min(e[0] for e in entries[1:])
    new_body = bytearray()
    cur_sec = first_data_sec
    new_entries = [entries[0][:]]

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        for i in range(1, 503):
            sec, csz, flags, usz = entries[i]
            raw_comp = dec[sec * 0x800 : sec * 0x800 + csz]
            if i in modified_indices:
                is_comp = (flags >> 16) == 1
                if is_comp:
                    in_lz = td_path / f"{i}.lz"
                    out_dec = td_path / f"{i}.dec"
                    in_lz.write_bytes(raw_comp)
                    subprocess.run([str(CODEC), "d", str(in_lz), str(out_dec), str(usz)], check=True)
                    unpacked = out_dec.read_bytes()
                else:
                    unpacked = raw_comp

                if i in mods_cdl:
                    unpacked = patch_cdl_file(unpacked, mods_cdl[i], warnings)
                if i in mods_bom:
                    unpacked = patch_bom_file(unpacked, mods_bom[i], warnings)

                new_usz = len(unpacked)
                if is_comp:
                    in_new = td_path / f"{i}.new.dec"
                    out_new = td_path / f"{i}.new.lz"
                    in_new.write_bytes(unpacked)
                    subprocess.run([str(CODEC), "c", str(in_new), str(out_new)], check=True)
                    new_comp = out_new.read_bytes()
                else:
                    new_comp = unpacked
                new_entries.append([cur_sec, len(new_comp), flags, new_usz])
                blob = new_comp
            else:
                new_entries.append([cur_sec, csz, flags, usz])
                blob = raw_comp

            new_body.extend(blob)
            pad = (0x800 - (len(blob) % 0x800)) % 0x800
            new_body.extend(b"\x00" * pad)
            cur_sec += (len(blob) + pad) // 0x800

    # Assemble new decrypted archive
    new_hdr = bytearray(first_data_sec * 0x800)
    for i, e in enumerate(new_entries):
        struct.pack_into("<4I", new_hdr, i * 16, *e)
    new_dec = bytes(new_hdr) + bytes(new_body)

    out_dec_path = OUT_DIR / "0001.ptbr.dec.bin"
    out_md5_path = OUT_DIR / "0001.md5"
    out_pgd_path = OUT_DIR / "0001.BIN"
    out_dec_path.write_bytes(new_dec)
    print(f"Wrote {out_dec_path} ({len(new_dec)} bytes, orig {len(dec)} bytes)")

    subprocess.run(["python3", str(MD5_TOOL), str(out_dec_path), str(out_md5_path)], check=True)
    subprocess.run([str(PGD_ENC), str(BASE_PGD), str(out_dec_path), str(out_pgd_path)], check=True)

    # Round-trip verify PGD decrypt + MD5 match
    verify_dec = OUT_DIR / "0001.verify.dec.bin"
    subprocess.run([str(PGD_DEC), str(out_pgd_path), str(verify_dec)], check=True)
    subprocess.run(["python3", str(MD5_TOOL), str(verify_dec), str(out_md5_path), "--verify"], check=True)
    verify_dec.unlink(missing_ok=True)

    if warnings:
        print(f"Warnings ({len(warnings)}, showing first 15):")
        for w in warnings[:15]:
            print("  -", w)


if __name__ == "__main__":
    main()
