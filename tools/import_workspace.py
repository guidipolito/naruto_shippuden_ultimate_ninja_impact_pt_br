#!/usr/bin/env python3
"""
Import translated CSV strings and edited PNG images from translation_workspace/translated/,
convert images back to exact pixel size/bpp/CLUT/PSP-swizzle format (using ffmpeg when resizing
is needed), rebuild 0001.BIN + 0001.md5, and patch the output ISO.
"""
import csv
import json
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

BASE_DEC = Path("work/decrypted/0001.dec.bin")
BASE_PGD = Path("work/extracted/PSP_GAME/INSDIR/0001.BIN")
CODEC = Path("work/tools/racjin_codec")
PGD_ENC = Path("work/tools/pgd_encrypt")
PGD_DEC = Path("work/tools/pgd_tool")
MD5_TOOL = Path("work/tools/update_md5.py")

CDL_JSON = Path("work/translation/cdl_en.json")
BOM_JSON = Path("work/translation/utf8_bom_en.json")

EXT = Path("translation_workspace/extracted")
TRN = Path("translation_workspace/translated")
MANIFEST_PATH = EXT / "images_manifest.json"
OUT_DIR = Path("work/out")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def swizzle(data: bytes, row_bytes: int, height: int) -> bytes:
    if row_bytes % 16 != 0 or height % 8 != 0:
        return data
    out = bytearray(len(data))
    blocks_x = row_bytes // 16
    dst = 0
    for by in range(height // 8):
        for bx in range(blocks_x):
            for r in range(8):
                src_y = by * 8 + r
                src_off = src_y * row_bytes + bx * 16
                out[dst : dst + 16] = data[src_off : src_off + 16]
                dst += 16
    return bytes(out)


def ensure_exact_size_with_ffmpeg(src_png: Path, w: int, h: int, td_path: Path) -> Path:
    with Image.open(src_png) as im:
        if im.size == (w, h):
            return src_png
    resized = td_path / f"resized_{src_png.name}"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(src_png),
            "-vf", f"scale={w}:{h}:flags=lanczos",
            "-pix_fmt", "rgba",
            str(resized),
        ],
        check=True,
    )
    return resized


def encode_rgba_to_texture(png_path: Path, w: int, h: int, bpp: int, swizzled: bool, td_path: Path):
    use_path = ensure_exact_size_with_ffmpeg(png_path, w, h, td_path)
    ncolors = 256 if bpp == 8 else 16
    im = Image.open(use_path).convert("RGBA")
    # Quantize with RGBAFASTOCTREE (supports alpha channel!)
    q = im.quantize(colors=ncolors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    pal_rgb = np.array(q.getpalette()[: ncolors * 3], dtype=np.uint8).reshape(-1, 3)
    # Build RGBA8888 palette preserving alpha by averaging alpha per index
    idx_arr = np.array(q, dtype=np.uint8)
    alpha_arr = np.array(im, dtype=np.uint8)[:, :, 3]
    clut = np.zeros((ncolors, 4), dtype=np.uint8)
    clut[: len(pal_rgb), :3] = pal_rgb
    for ci in range(ncolors):
        mask = idx_arr == ci
        if np.any(mask):
            clut[ci, 3] = int(np.round(alpha_arr[mask].mean()))
        else:
            clut[ci, 3] = 0
    clut_raw = clut.tobytes()

    flat = idx_arr.reshape(-1)
    if bpp == 8:
        pix_linear = flat.tobytes()
    else:
        lo = flat[0::2] & 0x0F
        hi = (flat[1::2] & 0x0F) << 4
        pix_linear = (lo | hi).astype(np.uint8).tobytes()

    rb = w if bpp == 8 else (w // 2)
    pix_out = swizzle(pix_linear, rb, h) if swizzled else pix_linear
    return pix_out, clut_raw


def sync_csv_to_json():
    csv_path = TRN / "strings.csv"
    if not csv_path.exists():
        print(f"No {csv_path} found; skipping string import.")
        return 0
    cdl = json.loads(CDL_JSON.read_text(encoding="utf-8"))
    bom = json.loads(BOM_JSON.read_text(encoding="utf-8"))

    cdl_updates = 0
    bom_updates = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pt = row.get("pt_br", "")
            rtype = row["type"]
            rel = row["file"]
            if rtype == "utf8_bom":
                sid = int(row["str_id"])
                if bom[rel][sid].get("pt_br", "") != pt:
                    bom[rel][sid]["pt_br"] = pt
                    bom_updates += 1
            elif rtype == "cdl":
                sub_id = int(row["sub_id"])
                str_id = int(row["str_id"])
                for b in cdl[rel]["blocks"]:
                    if b["sub_id"] == sub_id:
                        e = b["entries"][str_id]
                        if e.get("pt_br", "") != pt:
                            e["pt_br"] = pt
                            cdl_updates += 1

    CDL_JSON.write_text(json.dumps(cdl, ensure_ascii=False, indent=2), encoding="utf-8")
    BOM_JSON.write_text(json.dumps(bom, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Synced CSV -> JSON: {bom_updates} UTF-8 BOM changes, {cdl_updates} CDL! changes")
    return bom_updates + cdl_updates


def main():
    sync_csv_to_json()

    # Load manifest & find any edited PNGs placed in translation_workspace/translated/images/
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    img_mods_by_file = {}
    for entry in manifest:
        cand = TRN / "images" / entry["category"] / entry["name"]
        if cand.exists():
            img_mods_by_file.setdefault(entry["file_index"], []).append((entry, cand))

    print(f"Edited images found in {TRN / 'images'}: {sum(len(v) for v in img_mods_by_file.values())}")

    # Import string patching helpers from rebuild_0001.py
    import sys
    sys.path.insert(0, str(Path("work/tools").resolve()))
    import rebuild_0001 as r01

    dec = BASE_DEC.read_bytes()
    entries = [list(struct.unpack_from("<4I", dec, i * 16)) for i in range(503)]
    cdl_data = json.loads(CDL_JSON.read_text(encoding="utf-8"))
    bom_data = json.loads(BOM_JSON.read_text(encoding="utf-8"))

    mods_cdl = {
        info["file_index"]: info["blocks"]
        for info in cdl_data.values()
        if any(e.get("pt_br") for b in info["blocks"] for e in b["entries"])
    }
    mods_bom = {
        int(Path(rel).name.split("_")[0]): items
        for rel, items in bom_data.items()
        if any(it.get("pt_br") for it in items)
    }

    modified_indices = sorted(set(mods_cdl) | set(mods_bom) | set(img_mods_by_file))
    print(f"Total entries to repack: {len(modified_indices)}")

    warnings = []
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
                    unpacked = bytearray(out_dec.read_bytes())
                else:
                    unpacked = bytearray(raw_comp)

                # Apply edited images FIRST (before CDL! chunk offsets might shift)
                if i in img_mods_by_file:
                    for meta, png_path in img_mods_by_file[i]:
                        if meta["category"] == "png":
                            use_path = ensure_exact_size_with_ffmpeg(png_path, meta["width"], meta["height"], td_path)
                            blob_png = use_path.read_bytes()
                            if len(blob_png) > meta["max_bytes"]:
                                warnings.append(f"PNG {meta['name']} too large ({len(blob_png)} > {meta['max_bytes']} B); skipped")
                                continue
                            off = meta["offset"]
                            unpacked[off : off + meta["max_bytes"]] = blob_png + b"\x00" * (meta["max_bytes"] - len(blob_png))
                        else:
                            pix_out, clut_out = encode_rgba_to_texture(
                                png_path, meta["width"], meta["height"], meta["bpp"], meta["swizzled"], td_path
                            )
                            unpacked[meta["pix_offset"] : meta["pix_offset"] + meta["pix_size"]] = pix_out
                            unpacked[meta["clut_offset"] : meta["clut_offset"] + meta["clut_size"]] = clut_out

                if i in mods_cdl:
                    unpacked = bytearray(r01.patch_cdl_file(bytes(unpacked), mods_cdl[i], warnings))
                if i in mods_bom:
                    unpacked = bytearray(r01.patch_bom_file(bytes(unpacked), mods_bom[i], warnings))

                new_usz = len(unpacked)
                if is_comp:
                    in_new = td_path / f"{i}.new.dec"
                    out_new = td_path / f"{i}.new.lz"
                    in_new.write_bytes(unpacked)
                    subprocess.run([str(CODEC), "c", str(in_new), str(out_new)], check=True)
                    new_comp = out_new.read_bytes()
                else:
                    new_comp = bytes(unpacked)
                new_entries.append([cur_sec, len(new_comp), flags, new_usz])
                blob = new_comp
            else:
                new_entries.append([cur_sec, csz, flags, usz])
                blob = raw_comp

            new_body.extend(blob)
            pad = (0x800 - (len(blob) % 0x800)) % 0x800
            new_body.extend(b"\x00" * pad)
            cur_sec += (len(blob) + pad) // 0x800

    new_hdr = bytearray(first_data_sec * 0x800)
    for i, e in enumerate(new_entries):
        struct.pack_into("<4I", new_hdr, i * 16, *e)
    new_dec = bytes(new_hdr) + bytes(new_body)

    out_dec_path = OUT_DIR / "0001.ptbr.dec.bin"
    out_md5_path = OUT_DIR / "0001.md5"
    out_pgd_path = OUT_DIR / "0001.BIN"
    out_dec_path.write_bytes(new_dec)

    subprocess.run(["python3", str(MD5_TOOL), str(out_dec_path), str(out_md5_path)], check=True)
    subprocess.run([str(PGD_ENC), str(BASE_PGD), str(out_dec_path), str(out_pgd_path)], check=True)

    # Verify decrypt + MD5
    verify_dec = OUT_DIR / "0001.verify.dec.bin"
    subprocess.run([str(PGD_DEC), str(out_pgd_path), str(verify_dec)], check=True)
    subprocess.run(["python3", str(MD5_TOOL), str(verify_dec), str(out_md5_path), "--verify"], check=True)
    verify_dec.unlink(missing_ok=True)

    if warnings:
        print(f"Warnings ({len(warnings)}):")
        for w in warnings[:20]:
            print("  -", w)


if __name__ == "__main__":
    main()
