#!/usr/bin/env python3
"""
RTD2383L-CG -> LG LM195WD1-TLC1 (1600x900 @ 60Hz) Firmware Patcher & Realtek VLC Logo Tool

Usage:
  1) Patch original firmware (1600x900 timings + EDID + OSD centering):
       python patch_rtd2383l.py patch redmi_original.bin redmi_1600x900.bin

  2) Patch + inject custom 168x54 PNG boot logo (Realtek Hardware VLC):
       python patch_rtd2383l.py patch redmi_original.bin redmi_custom.bin --logo my_logo.png

  3) Extract current boot logo from a firmware dump to PNG:
       python patch_rtd2383l.py extract-logo redmi_original.bin extracted_logo.png
"""

import argparse
import hashlib
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. Binary patches (8051 / Keil C51, big-endian)
# ---------------------------------------------------------------------------
TIMING_AND_OSD_PATCHES = [
    # --- Bank 00: M-Domain init & SSC DCLK / DH_TOTAL limits ---
    (0x02488, "7F C0 7E D9 7D 02 7C 00", "7F EC 7E 07 7D 02 7C 00", "B00: DCLK_MAX SSC -> 133,100 kHz"),
    (0x02499, "7B C0 7A D9 79 02",       "7B EC 7A 07 79 02",       "B00: DCLK_MAX SSC (R1-R3) -> 133,100 kHz"),
    (0x024AB, "7E 08",                   "7E 07",                   "B00: DH_TOTAL_MIN hi -> 0x07 (1792)"),
    (0x024B4, "75 70 2C 75 6F 08",       "75 70 00 75 6F 07",       "B00: Clamp DH_TOTAL_MIN -> 1792"),
    (0x024E1, "7F 4A 7E B9 7D 01 7C 00", "7F 9A 7E 5A 7D 01 7C 00", "B00: DCLK_MIN SSC -> 88,730 kHz"),
    (0x024F5, "7B 4A 7A B9 79 01",       "7B 9A 7A 5A 79 01",       "B00: DCLK_MIN SSC (R1-R3) -> 88,730 kHz"),
    (0x02536, "75 70 2C 75 6F 09",       "75 70 00 75 6F 09",       "B00: Clamp DH_TOTAL_MAX -> 2304"),
    (0x02549, "75 6C 4A 75 6B B9 75 6A 01 75 69 00",
              "75 6C 9A 75 6B 5A 75 6A 01 75 69 00",                "B00: Fallback DCLK_MIN SSC -> 88,730 kHz"),
    (0x03892, "94 98 EE 94 08",          "94 08 EE 94 07",          "B00: Compare DH_TOTAL -> 1800"),
    (0x0C35D, "7F 2C",                   "7F 00",                   "B00: Shared DH_TOTAL_MIN/MAX lo -> 0x00"),
    (0x0E493, "75 3E 07 75 3F 80",       "75 3E 06 75 3F 40",       "B00: usHWidth -> 1600"),
    (0x0E499, "75 40 07 75 41 80",       "75 40 06 75 41 40",       "B00: usHBackWidth -> 1600"),
    (0x0E49F, "75 3C 08 75 3D 98",       "75 3C 07 75 3D 08",       "B00: usHTotal -> 1800"),
    (0x0E4AB, "75 46 04 75 47 38",       "75 46 03 75 47 84",       "B00: usVHeight -> 900"),
    (0x0E4B1, "75 48 04 75 49 38",       "75 48 03 75 49 84",       "B00: usVBackHeight -> 900"),
    (0x0E4B7, "75 44 04 75 45 65",       "75 44 03 75 45 E8",       "B00: usVTotal -> 1000"),

    # --- Bank 02: OOR validation & DCLK / DV_TOTAL / Aspect limits ---
    (0x258AF, "7C 08",                   "7C 07",                   "B02: Shared DH_TOTAL/DH_TOTAL_MIN hi -> 0x07"),
    (0x2594C, "94 CF E5 69 94 06",       "94 14 E5 69 94 05",       "B02: DV_TOTAL_MAX -> 1300"),
    (0x2A0F0, "94 80 E5 69 94 07",       "94 40 E5 69 94 06",       "B02: Compare DH_WIDTH -> 1600"),
    (0x2AB69, "7D 98",                   "7D 08",                   "B02: DH_TOTAL lo -> 0x08 (1800)"),
    (0x2AB7C, "7F 00 7E EE 7D 02 7C 00", "7F 60 7E 16 7D 02 7C 00", "B02: DCLK_MAX -> 136,800 kHz"),
    (0x2AB8D, "7F 00 7E 50 7D 2D 7C 19", "7F 00 7E 60 7D AD 7C 0E", "B02: DH_TOTAL * DCLK_MAX -> 246,240,000"),
    (0x2ABA1, "7F 2C 7E 08",             "7F 00 7E 07",             "B02: DH_TOTAL_MIN -> 1792"),
    (0x2ABB5, "7D 2C",                   "7D 00",                   "B02: DH_TOTAL_MIN lo -> 0x00 (1792)"),
    (0x2ABBA, "7B 00 7A EE 79 02 78 00", "7B 60 7A 16 79 02 78 00", "B02: DCLK_MAX (R0-R3) -> 136,800 kHz"),
    (0x2ABE9, "7B CF 7A 06",             "7B 14 7A 05",             "B02: DV_TOTAL_MAX -> 1300"),
    (0x2AD27, "75 69 07 75 6A 80",       "75 69 06 75 6A 40",       "B02: Aspect DH_WIDTH -> 1600"),
    (0x2AD6B, "75 69 07 75 6A 80",       "75 69 06 75 6A 40",       "B02: Aspect DH_WIDTH -> 1600"),
    (0x2C242, "7F 00 7E EE 7D 02 7C 00", "7F 60 7E 16 7D 02 7C 00", "B02: OOR Check DCLK_MAX -> 136,800 kHz"),
    (0x2C255, "7F B0 7E AD 7D 01 7C 00", "7F 80 7E 51 7D 01 7C 00", "B02: OOR Check DCLK_MIN -> 86,400 kHz"),
    (0x2C280, "94 46 E5 69 94 04",       "94 8C E5 69 94 03",       "B02: OOR Check DV_TOTAL_MIN -> 908"),
    (0x2CCA7, "94 80 E5 51 94 07",       "94 40 E5 51 94 06",       "B02: Check HWidth -> 1600"),
    (0x2CCB2, "94 38 E5 5B 94 04",       "94 84 E5 5B 94 03",       "B02: Check VHeight -> 900"),

    # --- Bank 02 & 03: OSD & Boot Logo positioning (1600x900) ---
    (0x2C423, "7C 01 7D 7D",             "7C 01 7D 2D",             "B02: OSD/Logo H span 381 -> 301"),
    (0x2C437, "7C 02 7D 76",             "7C 01 7D C2",             "B02: OSD/Logo V span 630 -> 450"),
    (0x349D4, "74 80 9F FF 74 07",       "74 40 9F FF 74 06",       "B03: OsdDispSetPosition DH_WIDTH -> 1600"),
    (0x34A18, "74 38 9F FB 74 04",       "74 84 9F FB 74 03",       "B03: OsdDispSetPosition DV_HEIGHT -> 900"),
    (0x321DC, "7B EC 7A 01",             "7B 92 7A 01",             "B03: Popup Y 492 -> 402"),
    (0x321E0, "7D C5 7C 00",             "7D 9D 7C 00",             "B03: Popup X 197 -> 157"),
    (0x33EAC, "74 0F 7D 7A",             "74 5B 7D 2A",             "B03: Submenu1 Y/X -> 859/298"),
    (0x33EDC, "74 0E 7D 77",             "74 5A 7D 27",             "B03: Submenu2 Y/X -> 858/295"),
    (0x33FC3, "74 04",                   "74 03",                   "B03: Submenu Y base high byte -> 0x03"),
    (0x396F8, "7B 3A 7A 02",             "7B 86 7A 01",             "B03: Main Menu Y 570 -> 390"),
    (0x396FC, "7D 0E 7C 01",             "7D BE 7C 00",             "B03: Main Menu X 270 -> 190"),
]

# DTD1 for 1600x900 @ 60Hz (108.00 MHz, Htot=1800, Vtot=1000, 434x236 mm)
DTD_1600X900 = bytes.fromhex("30 2A 40 C8 60 84 64 30 18 50 13 00 B2 EC 10 00 00 1E")


def fix_edid_checksum(buf: bytearray, start: int) -> int:
    csum = (256 - (sum(buf[start : start + 127]) & 0xFF)) & 0xFF
    buf[start + 127] = csum
    assert (sum(buf[start : start + 128]) & 0xFF) == 0
    return csum


def apply_base_patches(rom: bytearray) -> None:
    if len(rom) != 1048576:
        raise ValueError(f"Expected 1 MB (1048576 bytes) ROM, got {len(rom)} bytes")

    for off, exp_hex, new_hex, desc in TIMING_AND_OSD_PATCHES:
        exp_b = bytes.fromhex(exp_hex)
        new_b = bytes.fromhex(new_hex)
        actual = bytes(rom[off : off + len(exp_b)])
        if actual != exp_b:
            raise ValueError(f"Mismatch at 0x{off:05X} ({desc}): expected {exp_hex}, got {actual.hex(' ')}")
        rom[off : off + len(new_b)] = new_b

    # VGA EDID (0x22F54)
    rom[0x22F54 + 0x15] = 0x2B  # 43 cm
    rom[0x22F54 + 0x16] = 0x18  # 24 cm
    rom[0x22F54 + 0x36 : 0x22F54 + 0x48] = DTD_1600X900
    fix_edid_checksum(rom, 0x22F54)

    # HDMI EDID Base (0x22FD4)
    rom[0x22FD4 + 0x15] = 0x2B
    rom[0x22FD4 + 0x16] = 0x18
    rom[0x22FD4 + 0x36 : 0x22FD4 + 0x48] = DTD_1600X900
    fix_edid_checksum(rom, 0x22FD4)

    # HDMI CEA Ext (0x23054): clear native flag on VIC 16 and remove 1080p DTDs
    assert rom[0x23054 + 0x05] == 0x90
    rom[0x23054 + 0x05] = 0x10
    dtd_keep = bytes(rom[0x23054 + 0x3A : 0x23054 + 0x4C])
    rom[0x23054 + 0x28 : 0x23054 + 0x3A] = dtd_keep
    rom[0x23054 + 0x3A : 0x23054 + 0x5E] = bytes(36)
    fix_edid_checksum(rom, 0x23054)


# ---------------------------------------------------------------------------
# 2. Realtek RTD2xxx Hardware VLC Codec (14x3 tiles of 12x18 = 168x54 px)
# ---------------------------------------------------------------------------
VLC_LENGTHS = [1, 3, 4, 4, 4, 5, 5, 5, 6, 6, 6, 6, 7, 7, 7, 7]


def _build_vlc_codes():
    code = 0
    prev_len = 0
    codes = []
    for L in VLC_LENGTHS:
        code <<= (L - prev_len)
        codes.append([(code >> (L - 1 - k)) & 1 for k in range(L)])
        code += 1
        prev_len = L
    return codes


VLC_CODES = _build_vlc_codes()


def vlc_encode_nibbles(nibbles: list[int]) -> bytes:
    freq = Counter(nibbles)
    order = sorted(range(16), key=lambda x: (-freq[x], x))
    tbl_bytes = bytes((order[i] << 4) | order[i + 1] for i in range(0, 16, 2))
    sym_to_code = {sym: VLC_CODES[idx] for idx, sym in enumerate(order)}

    bits = []
    for n in nibbles:
        bits.extend(sym_to_code[n])
    while len(bits) % 8 != 0:
        bits.append(1)

    bs = bytearray()
    for i in range(0, len(bits), 8):
        b = 0
        for k in range(8):
            b |= (bits[i + k] << k)
        bs.append(b)

    bs_len = len(bs)
    return tbl_bytes + bytes([(bs_len >> 8) & 0xFF, bs_len & 0xFF]) + bytes(bs)


def vlc_decode_block(block: bytes, expected_nibbles: int = 42 * 54) -> list[int]:
    tbl_bytes = block[:8]
    bs_len = (block[8] << 8) | block[9]
    bs = block[10 : 10 + bs_len]
    tbl = []
    for b in tbl_bytes:
        tbl.append((b >> 4) & 0xF)
        tbl.append(b & 0xF)

    trie = {}
    for idx, cbits in enumerate(VLC_CODES):
        node = trie
        for bit in cbits:
            node = node.setdefault(bit, {})
        node["v"] = tbl[idx]

    out = []
    node = trie
    for byte in bs:
        for k in range(8):
            node = node[(byte >> k) & 1]
            if "v" in node:
                out.append(node["v"])
                node = trie
                if len(out) == expected_nibbles:
                    return out
    return out


def inject_logo(rom: bytearray, png_path: Path, thresh: int = 85, fg_rgb=(0xD8, 0xFF, 0xFF)) -> None:
    import numpy as np
    from PIL import Image

    im = Image.open(png_path).convert("RGB")
    im.thumbnail((168, 54), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (168, 54), (0, 0, 0))
    canvas.paste(im, ((168 - im.width) // 2, (54 - im.height) // 2))
    bw = (np.array(canvas).max(axis=2) >= thresh).astype(np.uint8)

    nibs = []
    for tr in range(3):
        for tc in range(14):
            tile = bw[tr * 18 : (tr + 1) * 18, tc * 12 : (tc + 1) * 12]
            for r in range(18):
                val = 0
                for c in range(12):
                    val = (val << 1) | int(tile[r, c])
                nibs.extend([(val >> 8) & 0xF, (val >> 4) & 0xF, val & 0xF])

    vlc_block = vlc_encode_nibbles(nibs)
    assert vlc_decode_block(vlc_block) == nibs

    # Store VLC block in Bank 06 free space (B06:9100 -> 0x69100)
    vlc_addr = 0x9100
    abs_addr = 0x60000 + vlc_addr
    rom[abs_addr : abs_addr + len(vlc_block)] = vlc_block

    # Update 8-byte font descriptor at B06:236B
    total_len = len(vlc_block)
    rom[0x6236B : 0x62373] = bytes([
        (total_len >> 8) & 0xFF, total_len & 0xFF,
        0x00, 0x00, 0x00,
        0xFF, (vlc_addr >> 8) & 0xFF, vlc_addr & 0xFF,
    ])

    # Update Palette #2 (B06:293C): Color 0 = Black, Color 1 = fg_rgb
    rom[0x6293C : 0x6293F] = bytes([0x00, 0x00, 0x00])
    rom[0x6293F : 0x62942] = bytes(fg_rgb)


def extract_logo(rom: bytes, out_png: Path) -> None:
    import numpy as np
    from PIL import Image

    desc = rom[0x6236B : 0x62373]
    total_len = (desc[0] << 8) | desc[1]
    vlc_addr = (desc[6] << 8) | desc[7]
    block = rom[0x60000 + vlc_addr : 0x60000 + vlc_addr + total_len]
    nibs = vlc_decode_block(block)

    fg = tuple(rom[0x6293F : 0x62942])
    bg = tuple(rom[0x6293C : 0x6293F])
    arr = np.zeros((54, 168, 3), dtype=np.uint8)
    arr[:, :] = bg
    for t in range(42):
        tr, tc = t // 14, t % 14
        tn = nibs[t * 54 : (t + 1) * 54]
        for r in range(18):
            val = (tn[r * 3] << 8) | (tn[r * 3 + 1] << 4) | tn[r * 3 + 2]
            for c in range(12):
                if (val >> (11 - c)) & 1:
                    arr[tr * 18 + r, tc * 12 + c] = fg
    Image.fromarray(arr).save(out_png)


def main():
    parser = argparse.ArgumentParser(description="RTD2383L-CG LM195WD1 Firmware Patcher & VLC Logo Tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_patch = sub.add_parser("patch", help="Patch original 1MB firmware for LM195WD1 (1600x900)")
    p_patch.add_argument("input_bin", type=Path)
    p_patch.add_argument("output_bin", type=Path)
    p_patch.add_argument("--logo", type=Path, default=None, help="Optional 168x54 PNG boot logo")
    p_patch.add_argument("--thresh", type=int, default=85, help="Brightness threshold (0-255)")

    p_ext = sub.add_parser("extract-logo", help="Extract boot logo from firmware to PNG")
    p_ext.add_argument("input_bin", type=Path)
    p_ext.add_argument("output_png", type=Path)

    args = parser.parse_args()
    if args.cmd == "patch":
        rom = bytearray(args.input_bin.read_bytes())
        apply_base_patches(rom)
        if args.logo:
            inject_logo(rom, args.logo, thresh=args.thresh)
        args.output_bin.write_bytes(rom)
        print(f"Saved {args.output_bin} ({len(rom)} bytes)")
        print(f"SHA-256: {hashlib.sha256(rom).hexdigest()}")
    elif args.cmd == "extract-logo":
        extract_logo(args.input_bin.read_bytes(), args.output_png)
        print(f"Extracted boot logo to {args.output_png}")


if __name__ == "__main__":
    main()
