#!/usr/bin/env python3
"""
Export ALL strings (as CSV) and ALL images (embedded PNGs + PSP 4bpp/8bpp textures as PNG)
from decrypted 0001.BIN into translation_workspace/extracted/, and initialize
translation_workspace/translated/ for the user to edit.
"""
import csv
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image

UNPACKED_DIR = Path("work/decrypted/0001_unpacked/unpacked")
CDL_JSON = Path("work/translation/cdl_en.json")
BOM_JSON = Path("work/translation/utf8_bom_en.json")

WS = Path("translation_workspace")
EXT = WS / "extracted"
TRN = WS / "translated"

for base in (EXT, TRN):
    (base / "images" / "png").mkdir(parents=True, exist_ok=True)
    (base / "images" / "textures_4bpp").mkdir(parents=True, exist_ok=True)
    (base / "images" / "textures_8bpp").mkdir(parents=True, exist_ok=True)


def unswizzle(data: bytes, row_bytes: int, height: int) -> bytes:
    if row_bytes % 16 != 0 or height % 8 != 0:
        return data
    out = bytearray(len(data))
    blocks_x = row_bytes // 16
    src = 0
    for by in range(height // 8):
        for bx in range(blocks_x):
            for r in range(8):
                dst_y = by * 8 + r
                dst_off = dst_y * row_bytes + bx * 16
                out[dst_off : dst_off + 16] = data[src : src + 16]
                src += 16
    return bytes(out)


def decode_texture_rgba(pix_raw: bytes, clut_raw: bytes, w: int, h: int, bpp: int, swizzled: bool) -> Image.Image:
    rb = w if bpp == 8 else (w // 2)
    pix = unswizzle(pix_raw, rb, h) if swizzled else pix_raw
    ncolors = 256 if bpp == 8 else 16
    pal = np.frombuffer(clut_raw[: ncolors * 4], dtype=np.uint8).reshape(ncolors, 4)
    if bpp == 8:
        idx = np.frombuffer(pix[: w * h], dtype=np.uint8).reshape(h, w)
    else:
        b = np.frombuffer(pix[: (w * h) // 2], dtype=np.uint8)
        idx = np.empty(len(b) * 2, dtype=np.uint8)
        idx[0::2] = b & 0x0F
        idx[1::2] = b >> 4
        idx = idx.reshape(h, w)
    rgba = pal[idx]
    return Image.fromarray(rgba, mode="RGBA")


def export_strings():
    rows = []
    # UTF-8 BOM strings
    if BOM_JSON.exists():
        bom = json.loads(BOM_JSON.read_text(encoding="utf-8"))
        for rel, items in bom.items():
            for i, it in enumerate(items):
                rows.append({
                    "row_id": f"bom:{rel}:{i}",
                    "type": "utf8_bom",
                    "file": rel,
                    "sub_id": "",
                    "str_id": i,
                    "offset": f"0x{it['offset']:x}",
                    "max_bytes": it["max_bytes"],
                    "en": it["en"],
                    "pt_br": it.get("pt_br", ""),
                })
    # CDL! strings
    if CDL_JSON.exists():
        cdl = json.loads(CDL_JSON.read_text(encoding="utf-8"))
        for rel, info in cdl.items():
            for b in info["blocks"]:
                sid = b["sub_id"]
                for e in b["entries"]:
                    rows.append({
                        "row_id": f"cdl:{rel}:{sid}:{e['id']}",
                        "type": "cdl",
                        "file": rel,
                        "sub_id": sid,
                        "str_id": e["id"],
                        "offset": f"0x{b['offset']:x}",
                        "max_bytes": "",
                        "en": e["en"],
                        "pt_br": e.get("pt_br", ""),
                    })

    fieldnames = ["row_id", "type", "file", "sub_id", "str_id", "offset", "max_bytes", "en", "pt_br"]
    for out_csv in (EXT / "strings.csv", TRN / "strings.csv"):
        with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    print(f"Exported {len(rows)} strings -> {EXT / 'strings.csv'} (and editable copy in {TRN / 'strings.csv'})")


def export_images():
    manifest = []
    png_count = 0
    t4_count = 0
    t8_count = 0

    files = sorted(UNPACKED_DIR.glob("*/*.bin"), key=lambda p: int(p.name.split("_")[0]))
    for f in files:
        rel = str(f.relative_to(UNPACKED_DIR))
        fidx = int(f.name.split("_")[0])
        data = f.read_bytes()

        # 1. Embedded PNGs
        pos = 0
        p_local = 0
        while True:
            idx = data.find(b"\x89PNG\r\n\x1a\n", pos)
            if idx == -1:
                break
            iend = data.find(b"IEND\xaeB`\x82", idx)
            if iend == -1:
                break
            png_bytes = data[idx : iend + 8]
            out_name = f"{fidx:03d}_png_{p_local}_{idx:06x}.png"
            out_path = EXT / "images" / "png" / out_name
            out_path.write_bytes(png_bytes)
            try:
                with Image.open(out_path) as im:
                    w, h = im.size
            except Exception:
                w, h = 0, 0
            manifest.append({
                "name": out_name,
                "category": "png",
                "file": rel,
                "file_index": fidx,
                "offset": idx,
                "max_bytes": len(png_bytes),
                "width": w,
                "height": h,
                "bpp": 0,
                "swizzled": False,
            })
            png_count += 1
            p_local += 1
            pos = iend + 8

        # 2. Single-texture 0x88880001 PSP textures (4bpp / 8bpp)
        pos = 0
        t_local = 0
        while True:
            idx = data.find(b"\x01\x00\x88\x88", pos)
            if idx == -1:
                break
            if idx + 0x40 <= len(data):
                hdr = struct.unpack_from("<16I", data, idx)
                if hdr[4] == 0x00010001 and hdr[5] == 1 and hdr[6] in (4, 5):
                    bpp = 4 if hdr[6] == 4 else 8
                    pix_off = hdr[9]
                    w = hdr[10] & 0xFFFF
                    h = (hdr[10] >> 16) & 0xFFFF
                    pix_sz = hdr[12]
                    clut_off = hdr[14]
                    clut_sz = 64 if bpp == 4 else 1024
                    expected_pix = (w * h * bpp) // 8
                    if (
                        w > 0
                        and h > 0
                        and pix_sz >= expected_pix
                        and idx + pix_off + pix_sz <= len(data)
                        and idx + clut_off + clut_sz <= len(data)
                    ):
                        pix_raw = data[idx + pix_off : idx + pix_off + expected_pix]
                        clut_raw = data[idx + clut_off : idx + clut_off + clut_sz]
                        swizzled = (w * bpp // 8) % 16 == 0 and h % 8 == 0
                        try:
                            im = decode_texture_rgba(pix_raw, clut_raw, w, h, bpp, swizzled)
                            cat = "textures_4bpp" if bpp == 4 else "textures_8bpp"
                            out_name = f"{fidx:03d}_tex_{t_local}_{idx:06x}_{w}x{h}.png"
                            out_path = EXT / "images" / cat / out_name
                            im.save(out_path)
                            manifest.append({
                                "name": out_name,
                                "category": cat,
                                "file": rel,
                                "file_index": fidx,
                                "offset": idx,
                                "pix_offset": idx + pix_off,
                                "pix_size": expected_pix,
                                "clut_offset": idx + clut_off,
                                "clut_size": clut_sz,
                                "width": w,
                                "height": h,
                                "bpp": bpp,
                                "swizzled": swizzled,
                            })
                            if bpp == 4:
                                t4_count += 1
                            else:
                                t8_count += 1
                            t_local += 1
                        except Exception:
                            pass
            pos = idx + 4

    (EXT / "images_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(f"Exported {png_count} embedded PNGs, {t4_count} 4bpp textures, {t8_count} 8bpp textures -> {EXT / 'images'}")
    print(f"Total images exported: {len(manifest)} (manifest: {EXT / 'images_manifest.json'})")


def main():
    export_strings()
    export_images()


if __name__ == "__main__":
    main()
