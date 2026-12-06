#!/usr/bin/env python3
# iMorph Forever 1.5.340 China Simplified Chinese patch builder.
# The patcher uses a CJK font already installed on the user's Windows PC.
# No font file is bundled with or uploaded by this project.

import io
import json
import os
import re
import struct
import sys
import traceback
import zipfile
import zlib
from pathlib import Path

from fontTools.ttLib import TTFont, TTCollection
from fontTools.subset import Options, Subsetter

EXPECTED_ZIP = "iMorph-1.5.340(menu)[China 1.60.1.71309].zip"
DLL_NAME = "iMorph.dll"
XREF_NAME = "iMorph-1.5.340-China-ui-string-xrefs.json"
TRANSLATION_NAME = "iMorph-1.5.340-China-ui-strings-zh-CN.json"

# Preserve technical identifiers that may also be used as JSON keys, model
# properties, equipment-slot tokens, or spell-data field names. Translating
# these globally could silently make existing presets or lookups incompatible.
PROTECTED_INTERNAL_STRINGS = {
    "modelId", "spellVisualKitId", "yaw", "pitch", "roll", "s_x", "s_y", "s_z",
    "modeles", "newSpell", "Flags", "MainHand", "OffHand",
    "MissileAttachment", "MissileDestinationAttachment",
    "MissileCastPositionerID", "MissileImpactPositionerID",
    "MissileTargetingKit", "HostileSpellVisualID", "CasterSpellVisualID",
    "SpellVisualMissileSetID", "LowViolenceSpellVisualID",
    "RaidSpellVisualMissileSetID",
    "ReducedUnexpectedCameraMovementSpellVisualID",
}

# Fixed sites independently decoded in iMorph 1.5.340 China, exact target build 1.60.1.71309.
FONT_LEA_FILE = 0x4C0E4       # lea r11, [rip+disp32]
GLYPH_LEA_FILE = 0x4C0A8      # lea r14, [rip+disp32]
FONT_SIZE_ECX_FILE = 0x4C0B8  # mov ecx, imm32
FONT_SIZE_R8D_FILE = 0x4C1B6  # mov r8d, imm32
FONT_LEA_BYTES = bytes.fromhex("4c 8d 1d 37 af 05 00")
GLYPH_LEA_BYTES = bytes.fromhex("4c 8d 35 a9 de 05 00")
FONT_SIZE_ECX_BYTES = bytes.fromhex("b9 70 25 00 00")
FONT_SIZE_R8D_BYTES = bytes.fromhex("41 b8 70 25 00 00")


def app_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_file(name):
    candidates = [
        Path(getattr(sys, "_MEIPASS", app_dir())),
        app_dir(),
        app_dir().parent,
        Path.cwd(),
    ]
    for base in candidates:
        p = base / name
        if p.is_file():
            return p
    return candidates[0] / name


def pause(message="按 Enter 退出..."):
    if sys.stdin.isatty():
        try:
            input(message)
        except EOFError:
            pass


def choose_file(title, filetypes):
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(title=title, filetypes=filetypes)
        root.destroy()
        return Path(selected) if selected else None
    except Exception:
        return None


def locate_input_zip():
    if len(sys.argv) > 1:
        p = Path(sys.argv[1].strip('"')).expanduser()
        if p.is_file():
            return p
    candidates = [app_dir() / EXPECTED_ZIP, Path.cwd() / EXPECTED_ZIP]
    for p in candidates:
        if p.is_file():
            return p
    for folder in (app_dir(), Path.cwd()):
        matches = sorted(folder.glob("*1.60.1.71309*.zip"))
        if matches:
            return matches[0]
    return choose_file("选择原始 iMorph 1.5.353 ZIP 压缩包", [("ZIP 文件", "*.zip"), ("所有文件", "*.*")])


def windows_font_candidates():
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    fonts = windir / "Fonts"
    names = [
        "msyh.ttc", "msyh.ttf", "msyhbd.ttc",
        "simhei.ttf", "simsun.ttc", "simkai.ttf",
        "Deng.ttf", "Dengl.ttf", "Dengb.ttf",
        "mingliu.ttc", "mingliub.ttc",
    ]
    return [fonts / n for n in names if (fonts / n).is_file()]


def unicode_cmap(font):
    values = set()
    if "cmap" not in font:
        return values
    for table in font["cmap"].tables:
        if table.isUnicode():
            values.update(table.cmap.keys())
    return values


def load_best_ttf_face(font_path, required):
    candidates = []
    suffix = font_path.suffix.lower()
    if suffix in (".ttc", ".otc"):
        collection = TTCollection(str(font_path), lazy=False)
        fonts = collection.fonts
        for index, font in enumerate(fonts):
            if "glyf" not in font:
                continue
            cmap = unicode_cmap(font)
            score = len(required & cmap)
            candidates.append((score, index, font, cmap))
    else:
        font = TTFont(str(font_path), lazy=False)
        if "glyf" not in font:
            raise RuntimeError("所选字体是 CFF/OpenType 轮廓；目标 iMorph 的字体解析器需要 TrueType glyf 字体。")
        cmap = unicode_cmap(font)
        candidates.append((len(required & cmap), 0, font, cmap))

    if not candidates:
        raise RuntimeError("没有找到可供 iMorph 使用的 TrueType glyf 字体。请改选 .ttf 或含 glyf 的 .ttc。")

    candidates.sort(key=lambda item: item[0], reverse=True)
    score, index, font, cmap = candidates[0]
    missing = sorted(required - cmap)
    if missing:
        preview = ", ".join("U+%04X" % cp for cp in missing[:16])
        raise RuntimeError(
            "字体缺少 %d 个需要显示的字符（例如 %s）。请换用覆盖简体中文的 Windows 字体。" %
            (len(missing), preview)
        )
    return font, index, score


def make_font_subset(font_path, translations):
    required = set(range(0x20, 0x7F))
    required.update(range(0xA0, 0x100))
    for value in translations.values():
        required.update(ord(ch) for ch in value if ord(ch) >= 0x20)
    required = {cp for cp in required if cp <= 0xFFFF}
    font, face_index, _ = load_best_ttf_face(font_path, required)

    options = Options()
    options.layout_features = ["*"]
    options.name_IDs = [1, 2, 3, 4, 5, 6]
    options.name_legacy = False
    options.name_languages = [0x409]
    options.hinting = False
    options.glyph_names = False
    options.recalc_bounds = True
    subsetter = Subsetter(options=options)
    subsetter.populate(unicodes=sorted(required))
    subsetter.subset(font)

    if "glyf" not in font or "CFF " in font:
        raise RuntimeError("字体子集化后不是 stb_truetype 可读取的 TrueType glyf 格式。")

    output = io.BytesIO()
    font.save(output, reorderTables=True)
    font_bytes = output.getvalue()
    # Verify the generated subset is a readable TTF and still contains the requested map.
    check = TTFont(io.BytesIO(font_bytes), lazy=False)
    cmap = unicode_cmap(check)
    missing = sorted(required - cmap)
    if missing:
        raise RuntimeError("生成的字体子集仍缺少字符：" + ", ".join("U+%04X" % cp for cp in missing[:16]))
    return font_bytes, required, face_index


def stb_literal_compress(data):
    # Valid stb_compress stream made entirely of literal blocks. This is larger
    # than the optimal stb output, but fully supported by stb_decompress and
    # independent of any external compressor binary.
    output = bytearray()
    output.extend(b"\x57\xbc\x00\x00")
    output.extend(b"\x00\x00\x00\x00")
    output.extend(struct.pack(">I", len(data)))
    output.extend(struct.pack(">I", 0x40000))

    pos = 0
    while pos < len(data):
        chunk = data[pos:pos + 65536]
        n = len(chunk)
        if n <= 32:
            output.append(0x20 + n - 1)
        elif n <= 2048:
            output.extend(struct.pack(">H", 0x0800 + n - 1))
        else:
            output.extend((0x07, ((n - 1) >> 8) & 0xFF, (n - 1) & 0xFF))
        output.extend(chunk)
        pos += n

    output.extend(b"\x05\xfa")
    output.extend(struct.pack(">I", zlib.adler32(data) & 0xFFFFFFFF))
    return bytes(output)


def stb_literal_decompress(data):
    if len(data) < 22 or data[:4] != b"\x57\xbc\x00\x00":
        raise RuntimeError("STB 压缩流头部不正确。")
    expected = struct.unpack_from(">I", data, 8)[0]
    pos = 16
    out = bytearray()
    while pos < len(data):
        tag = data[pos]
        if tag == 0x05:
            if pos + 6 > len(data) or data[pos:pos + 2] != b"\x05\xfa":
                raise RuntimeError("STB 压缩流结束标记错误。")
            expected_adler = struct.unpack_from(">I", data, pos + 2)[0]
            break
        if 0x20 <= tag <= 0x3F:
            n = tag - 0x20 + 1
            pos += 1
        elif 0x08 <= tag <= 0x0F:
            if pos + 2 > len(data):
                raise RuntimeError("STB 字面量块被截断。")
            n = struct.unpack_from(">H", data, pos)[0] - 0x0800 + 1
            pos += 2
        elif tag == 0x07:
            if pos + 3 > len(data):
                raise RuntimeError("STB 长字面量块被截断。")
            n = ((data[pos + 1] << 8) | data[pos + 2]) + 1
            pos += 3
        else:
            raise RuntimeError("内部验证器遇到非字面量 STB token：0x%02X" % tag)
        if n <= 0 or pos + n > len(data):
            raise RuntimeError("STB 字面量长度越界。")
        out.extend(data[pos:pos + n])
        pos += n
    else:
        raise RuntimeError("STB 压缩流没有结束标记。")

    if len(out) != expected:
        raise RuntimeError("STB 解压长度不匹配：%d != %d" % (len(out), expected))
    if (zlib.adler32(out) & 0xFFFFFFFF) != expected_adler:
        raise RuntimeError("STB 解压校验和不匹配。")
    return bytes(out)


def encode_imgui_base85(data):
    if len(data) % 4:
        raise RuntimeError("Base85 输入长度必须是 4 的倍数。")
    output = bytearray()
    for pos in range(0, len(data), 4):
        value = int.from_bytes(data[pos:pos + 4], "little")
        for _ in range(5):
            digit = value % 85
            value //= 85
            ch = digit + 35
            if ch >= 0x5C:
                ch += 1
            output.append(ch)
    return bytes(output)


def decode_imgui_base85(data):
    if len(data) % 5:
        raise RuntimeError("Base85 字符长度必须是 5 的倍数。")
    output = bytearray()
    for pos in range(0, len(data), 5):
        value = 0
        multiplier = 1
        for ch in data[pos:pos + 5]:
            digit = ch - 36 if ch >= 0x5C else ch - 35
            if digit < 0 or digit >= 85:
                raise RuntimeError("Base85 字符集不合法。")
            value += digit * multiplier
            multiplier *= 85
        if value > 0xFFFFFFFF:
            raise RuntimeError("Base85 数据块超出 32 位。")
        output.extend(struct.pack("<I", value))
    return bytes(output)


def make_glyph_ranges(codepoints):
    ordered = sorted(codepoints)
    pairs = []
    if not ordered:
        raise RuntimeError("字体字形范围为空。")
    start = previous = ordered[0]
    for cp in ordered[1:]:
        if cp == previous + 1:
            previous = cp
            continue
        pairs.extend((start, previous))
        start = previous = cp
    pairs.extend((start, previous))
    pairs.append(0)
    return b"".join(struct.pack("<H", value) for value in pairs)


def align(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def read_pe(buf):
    if buf[:2] != b"MZ":
        raise RuntimeError("文件不是 Windows PE。")
    pe = struct.unpack_from("<I", buf, 0x3C)[0]
    if buf[pe:pe + 4] != b"PE\x00\x00":
        raise RuntimeError("PE 签名不正确。")
    number_sections = struct.unpack_from("<H", buf, pe + 6)[0]
    optional_size = struct.unpack_from("<H", buf, pe + 20)[0]
    opt = pe + 24
    if struct.unpack_from("<H", buf, opt)[0] != 0x20B:
        raise RuntimeError("目标 DLL 不是 PE32+ x64。")
    section_alignment = struct.unpack_from("<I", buf, opt + 32)[0]
    file_alignment = struct.unpack_from("<I", buf, opt + 36)[0]
    size_headers = struct.unpack_from("<I", buf, opt + 60)[0]
    sections_off = opt + optional_size
    sections = []
    for i in range(number_sections):
        p = sections_off + i * 40
        name = buf[p:p + 8].split(b"\x00", 1)[0].decode("ascii", "replace")
        virtual_size, virtual_address, raw_size, raw_ptr = struct.unpack_from("<IIII", buf, p + 8)
        sections.append({
            "name": name, "virtual_size": virtual_size, "virtual_address": virtual_address,
            "raw_size": raw_size, "raw_ptr": raw_ptr, "header": p,
        })
    return {
        "pe": pe, "opt": opt, "number_sections": number_sections,
        "optional_size": optional_size, "sections_off": sections_off,
        "section_alignment": section_alignment, "file_alignment": file_alignment,
        "size_headers": size_headers, "sections": sections,
    }


def file_offset_to_rva(peinfo, file_offset):
    for sec in peinfo["sections"]:
        if sec["raw_ptr"] <= file_offset < sec["raw_ptr"] + sec["raw_size"]:
            return sec["virtual_address"] + file_offset - sec["raw_ptr"]
    return None


def rva_to_file_offset(peinfo, rva):
    for sec in peinfo["sections"]:
        span = max(sec["virtual_size"], sec["raw_size"])
        if sec["virtual_address"] <= rva < sec["virtual_address"] + span:
            off = sec["raw_ptr"] + rva - sec["virtual_address"]
            if off < sec["raw_ptr"] + sec["raw_size"]:
                return off
    return None


def append_section(buf, data, name=b".l10n"):
    info = read_pe(buf)
    if len(name) > 8:
        raise RuntimeError("PE 节名称最长为 8 字节。")
    header = info["sections_off"] + info["number_sections"] * 40
    if header + 40 > info["size_headers"]:
        raise RuntimeError("PE 头部没有足够空间添加新节，拒绝冒险改写。")
    first_raw = min(s["raw_ptr"] for s in info["sections"] if s["raw_ptr"])
    if header + 40 > first_raw:
        raise RuntimeError("新增节头将覆盖第一个数据节，拒绝继续。")

    section_alignment = info["section_alignment"]
    file_alignment = info["file_alignment"]
    max_va_end = max(
        s["virtual_address"] + max(s["virtual_size"], s["raw_size"])
        for s in info["sections"]
    )
    new_va = align(max_va_end, section_alignment)
    new_raw = align(len(buf), file_alignment)
    raw_size = align(len(data), file_alignment)
    virtual_size = len(data)

    if new_raw > len(buf):
        buf.extend(b"\x00" * (new_raw - len(buf)))
    buf.extend(data)
    if raw_size > len(data):
        buf.extend(b"\x00" * (raw_size - len(data)))

    # IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ
    sh = bytearray(40)
    sh[:8] = name.ljust(8, b"\x00")
    struct.pack_into("<IIII", sh, 8, virtual_size, new_va, raw_size, new_raw)
    struct.pack_into("<I", sh, 36, 0x40000040)
    buf[header:header + 40] = sh

    struct.pack_into("<H", buf, info["pe"] + 6, info["number_sections"] + 1)
    struct.pack_into("<I", buf, info["opt"] + 8,
                     struct.unpack_from("<I", buf, info["opt"] + 8)[0] + raw_size)
    struct.pack_into("<I", buf, info["opt"] + 56, align(new_va + virtual_size, section_alignment))
    struct.pack_into("<I", buf, info["opt"] + 64, 0)  # PE checksum is optional for this unsigned DLL.
    return new_va, new_raw, virtual_size


def patch_rip_rel32(buf, peinfo, instruction_file, expected_bytes, target_rva):
    actual = bytes(buf[instruction_file:instruction_file + 7])
    if actual != expected_bytes:
        raise RuntimeError(
            "固定代码位点校验失败：文件偏移 0x%X，实际 %s，预期 %s" %
            (instruction_file, actual.hex(" "), expected_bytes.hex(" "))
        )
    instruction_rva = file_offset_to_rva(peinfo, instruction_file)
    if instruction_rva is None:
        raise RuntimeError("RIP 指令不在任何 PE 节中。")
    displacement = target_rva - (instruction_rva + 7)
    if not -(2 ** 31) <= displacement < 2 ** 31:
        raise RuntimeError("新增数据距离代码过远，RIP-relative 位移溢出。")
    struct.pack_into("<i", buf, instruction_file + 3, displacement)


def read_ascii_cstring(buf, offset):
    if offset < 0 or offset >= len(buf):
        return None
    end = buf.find(b"\x00", offset, min(len(buf), offset + 2048))
    if end < 0:
        return None
    try:
        return buf[offset:end].decode("ascii")
    except UnicodeDecodeError:
        return None


def valid_string_xref(buf, peinfo, entry, ref):
    instruction = ref.get("instruction_file_offset")
    displacement = ref.get("displacement_file_offset")
    if not isinstance(instruction, int) or displacement != instruction + 3:
        return False
    raw = bytes(buf[instruction:instruction + 7])
    if len(raw) != 7 or not (0x40 <= raw[0] <= 0x4F):
        return False
    if raw[1] not in (0x8D, 0x8B) or (raw[2] & 0xC7) != 0x05:
        return False
    expected_opcode = ref.get("opcode")
    if expected_opcode == "LEA" and raw[1] != 0x8D:
        return False
    if expected_opcode == "MOV" and raw[1] != 0x8B:
        return False
    instruction_rva = file_offset_to_rva(peinfo, instruction)
    if instruction_rva is None:
        return False
    displacement_value = struct.unpack_from("<i", buf, instruction + 3)[0]
    calculated_target = instruction_rva + 7 + displacement_value
    if calculated_target != ref.get("target_rva"):
        return False
    target_file = rva_to_file_offset(peinfo, calculated_target)
    if target_file != ref.get("target_file_offset"):
        return False
    return read_ascii_cstring(buf, target_file) == entry.get("string")


def translate_strings(dll, translations, xrefs, section, section_va):
    peinfo = read_pe(dll)
    cursor = 0
    mapping = {}
    # Build UTF-8 null-terminated labels inside the new read-only section.
    for original, translated in translations.items():
        if original == translated or original in PROTECTED_INTERNAL_STRINGS:
            continue
        encoded = translated.encode("utf-8")
        if b"\x00" in encoded:
            continue
        cursor = align(cursor, 4)
        mapping[original] = (cursor, encoded + b"\x00")
        cursor += len(encoded) + 1

    valid_by_original = {}
    skipped = 0
    for entry in ([] if font_only else xrefs.get("entries", [])):
        original = entry.get("string")
        if original not in mapping:
            continue
        refs = []
        seen = set()
        for ref in entry.get("references", []):
            file_off = ref.get("instruction_file_offset")
            if file_off in seen:
                continue
            seen.add(file_off)
            if valid_string_xref(dll, peinfo, entry, ref):
                refs.append(ref)
            else:
                skipped += 1
        if refs:
            valid_by_original[original] = refs

    output = bytearray(section)
    patched_refs = 0
    patched_strings = 0
    for original, refs in valid_by_original.items():
        offset, data = mapping[original]
        target_rva = section_va + offset
        for ref in refs:
            instruction = ref["instruction_file_offset"]
            instruction_rva = file_offset_to_rva(peinfo, instruction)
            displacement = target_rva - (instruction_rva + 7)
            if not -(2 ** 31) <= displacement < 2 ** 31:
                raise RuntimeError("字符串 RIP-relative 位移溢出：" + original)
            struct.pack_into("<i", dll, instruction + 3, displacement)
            patched_refs += 1
        patched_strings += 1

    # Only append strings that have at least one validated code reference.
    used = set(valid_by_original.keys())
    for original, (offset, data) in mapping.items():
        if original in used:
            output.extend(b"\x00" * (offset - len(output)) if offset > len(output) else b"")
            output.extend(data)

    return output, {
        "translated_strings": patched_strings,
        "patched_code_references": patched_refs,
        "rejected_candidate_references": skipped,
        "translation_keys_without_valid_xrefs": sorted(set(mapping) - used),
    }


def build_patch(input_zip):
    xref_path = resource_file(XREF_NAME)
    translation_path = resource_file(TRANSLATION_NAME)
    if not xref_path.is_file() or not translation_path.is_file():
        raise RuntimeError("缺少词条表或 xref 数据文件。请把它们与补丁工具放在一起，或使用项目提供的完整工具包。")

    xrefs = json.loads(xref_path.read_text(encoding="utf-8"))
    translations_doc = json.loads(translation_path.read_text(encoding="utf-8"))
    translations = translations_doc["translations"]
    font_only = os.environ.get("IMORPH_FONT_ONLY") == "1"
    translation_batch = os.environ.get("IMORPH_TRANSLATION_BATCH", "").upper()
    translation_items = list(translations.items())
    midpoint = (len(translation_items) + 1) // 2
    if translation_batch == "A":
        allowed_translation_keys = {key for key, _ in translation_items[:midpoint]}
    elif translation_batch == "B":
        allowed_translation_keys = {key for key, _ in translation_items[midpoint:]}
    else:
        allowed_translation_keys = set(translations)

    with zipfile.ZipFile(input_zip, "r") as archive:
        names = archive.namelist()
        if DLL_NAME not in names:
            raise RuntimeError("压缩包中找不到根目录 iMorph.dll。")
        original_dll = archive.read(DLL_NAME)

    dll = bytearray(original_dll)
    peinfo = read_pe(dll)
    if not any(s["name"] == ".text" for s in peinfo["sections"]):
        raise RuntimeError("目标 DLL 缺少 .text 节。")
    if len(dll) != 863960:
        raise RuntimeError("DLL 大小与已核验的目标版本不一致（应为 863960 字节）。")
    if b"imgui_impl_dx12" not in dll or b"ProggyClean.ttf" not in dll:
        raise RuntimeError("DLL 特征校验失败，不是已核验的 iMorph 1.5.340 China 目标文件。")

    # Build font data exclusively from a font installed on this PC.
    font_path = os.environ.get("IMORPH_ZH_FONT") or getattr(build_patch, "font_path", None)
    if not font_path:
        candidates = windows_font_candidates()
        font_path = candidates[0] if candidates else None
    if not font_path:
        font_path = choose_file(
            "选择本机 Windows 简体中文字体（例如 msyh.ttc、simhei.ttf 或 simsun.ttc）",
            [("TrueType 字体", "*.ttf *.ttc"), ("所有文件", "*.*")]
        )
    if not font_path or not Path(font_path).is_file():
        raise RuntimeError("没有选择可用的简体中文 TrueType 字体。")
    font_path = Path(font_path)

    ttf_bytes, codepoints, face_index = make_font_subset(font_path, translations)
    padded_ttf = ttf_bytes
    for _ in range(8):
        compressed = stb_literal_compress(padded_ttf)
        if len(compressed) % 4 == 0:
            break
        padded_ttf += b"\x00"
    else:
        raise RuntimeError("无法把字体压缩数据调整到 4 字节对齐。")

    if len(compressed) >= 2 ** 32:
        raise RuntimeError("字体压缩数据过大。")
    if stb_literal_decompress(compressed) != padded_ttf:
        raise RuntimeError("STB 字体压缩流回读验证失败。")
    base85 = encode_imgui_base85(compressed)
    if decode_imgui_base85(base85) != compressed:
        raise RuntimeError("ImGui Base85 编码回读验证失败。")

    # The native decoder centers R11 two bytes into each five-character group.
    # It consumes the group beginning at [R11-2], so the code pointer is base85_start + 2.
    data = bytearray()
    data.extend(base85)
    data.append(0)
    font_offset = 0
    glyph_offset = align(len(data), 4)
    if glyph_offset > len(data):
        data.extend(b"\x00" * (glyph_offset - len(data)))
    ranges = make_glyph_ranges(codepoints)
    data.extend(ranges)
    string_start = align(len(data), 4)
    if string_start > len(data):
        data.extend(b"\x00" * (string_start - len(data)))

    # Pre-compute translated string layout in the same data section.
    strings_doc = translations_doc
    string_offsets = {}
    string_cursor = string_start
    for original, translated in ({} if font_only else translations).items():
        if original not in allowed_translation_keys:
            continue
        if original == translated or original in PROTECTED_INTERNAL_STRINGS:
            continue
        value = translated.encode("utf-8")
        if b"\x00" in value:
            continue
        string_cursor = align(string_cursor, 4)
        string_offsets[original] = (string_cursor, value + b"\x00")
        string_cursor += len(value) + 1
    if string_cursor > len(data):
        data.extend(b"\x00" * (string_cursor - len(data)))
    for original, (offset, value) in string_offsets.items():
        data[offset:offset + len(value)] = value

    # Add a new read-only PE section and patch the default ImGui font loader.
    section_va, section_raw, section_size = append_section(dll, bytes(data))
    peinfo = read_pe(dll)
    patch_rip_rel32(dll, peinfo, FONT_LEA_FILE, FONT_LEA_BYTES, section_va + font_offset + 2)
    patch_rip_rel32(dll, peinfo, GLYPH_LEA_FILE, GLYPH_LEA_BYTES, section_va + glyph_offset)
    if bytes(dll[FONT_SIZE_ECX_FILE:FONT_SIZE_ECX_FILE + 5]) != FONT_SIZE_ECX_BYTES:
        raise RuntimeError("字体压缩长度第一个固定指令校验失败。")
    if bytes(dll[FONT_SIZE_R8D_FILE:FONT_SIZE_R8D_FILE + 6]) != FONT_SIZE_R8D_BYTES:
        raise RuntimeError("字体压缩长度第二个固定指令校验失败。")
    # These native immediates bound the Base85 character stream, not the decoded
    # STB byte count. The original value 0x2570 matches the original Base85 text length.
    struct.pack_into("<I", dll, FONT_SIZE_ECX_FILE + 1, len(base85))
    struct.pack_into("<I", dll, FONT_SIZE_R8D_FILE + 2, len(base85))

    # Patch only string xrefs whose instruction bytes, target RVA and original text all validate.
    xref_peinfo = read_pe(dll)
    patched_refs = 0
    patched_strings = 0
    rejected_refs = 0
    no_xref = []
    patched_string_checks = []
    for entry in xrefs.get("entries", []):
        original = entry.get("string")
        if original not in string_offsets:
            continue
        offset, _ = string_offsets[original]
        refs = []
        seen = set()
        for ref in entry.get("references", []):
            ins = ref.get("instruction_file_offset")
            if ins in seen:
                continue
            seen.add(ins)
            # Only redirect address-producing LEA references. MOV references may
            # read the first bytes of an identifier for comparisons/hash logic.
            if ref.get("opcode") != "LEA":
                rejected_refs += 1
                continue
            if valid_string_xref(dll, xref_peinfo, entry, ref):
                refs.append(ref)
            else:
                rejected_refs += 1
        if not refs:
            no_xref.append(original)
            continue
        new_rva = section_va + offset
        expected_text = translations[original].encode("utf-8") + b"\x00"
        for ref in refs:
            ins = ref["instruction_file_offset"]
            ins_rva = file_offset_to_rva(xref_peinfo, ins)
            disp = new_rva - (ins_rva + 7)
            if not -(2 ** 31) <= disp < 2 ** 31:
                raise RuntimeError("字符串偏移超出 x64 RIP-relative 范围。")
            struct.pack_into("<i", dll, ins + 3, disp)
            patched_string_checks.append((ins, new_rva, expected_text, original))
            patched_refs += 1
        patched_strings += 1

    # Independently verify every translated LEA now resolves to its new UTF-8 string.
    post = read_pe(dll)
    l10n_section = next((s for s in post["sections"] if s["name"] == ".l10n"), None)
    if l10n_section is None or l10n_section["virtual_address"] != section_va:
        raise RuntimeError("新增 .l10n 节没有通过回读验证。")
    if len(patched_string_checks) != patched_refs:
        raise RuntimeError("字符串引用验证记录数量不匹配。")
    for ins, expected_rva, expected_text, original in patched_string_checks:
        ins_rva = file_offset_to_rva(post, ins)
        actual_disp = struct.unpack_from("<i", dll, ins + 3)[0]
        actual_rva = ins_rva + 7 + actual_disp
        if actual_rva != expected_rva:
            raise RuntimeError("字符串指针回读地址不匹配：" + original)
        target_file = rva_to_file_offset(post, actual_rva)
        if target_file is None or bytes(dll[target_file:target_file + len(expected_text)]) != expected_text:
            raise RuntimeError("中文字符串回读内容不匹配：" + original)

    # Independent verification of all fixed font pointers and patched translation references.
    font_disp = struct.unpack_from("<i", dll, FONT_LEA_FILE + 3)[0]
    glyph_disp = struct.unpack_from("<i", dll, GLYPH_LEA_FILE + 3)[0]
    font_rva = file_offset_to_rva(post, FONT_LEA_FILE) + 7 + font_disp
    glyph_rva = file_offset_to_rva(post, GLYPH_LEA_FILE) + 7 + glyph_disp
    expected_font_rva = section_va + font_offset + 2
    expected_glyph_rva = section_va + glyph_offset
    if font_rva != expected_font_rva or glyph_rva != expected_glyph_rva:
        raise RuntimeError(
            "新增字体/字形范围指针回读不匹配：font=%s expected=%s; glyph=%s expected=%s; section=%s; font_disp=%s; glyph_disp=%s" %
            (hex(font_rva), hex(expected_font_rva), hex(glyph_rva), hex(expected_glyph_rva),
             hex(section_va), hex(font_disp), hex(glyph_disp))
        )
    if struct.unpack_from("<I", dll, FONT_SIZE_ECX_FILE + 1)[0] != len(base85):
        raise RuntimeError("字体 Base85 字符长度 patch 回读不匹配。")
    if struct.unpack_from("<I", dll, FONT_SIZE_R8D_FILE + 2)[0] != len(base85):
        raise RuntimeError("字体 Base85 字符长度 patch 回读不匹配。")

    if font_only:
        suffix = "-font-only-diagnostic-zh-CN-patched.zip"
    elif translation_batch in ("A", "B"):
        suffix = "-batch-" + translation_batch + "-zh-CN-patched.zip"
    else:
        suffix = "-zh-CN-patched.zip"
    output_zip = input_zip.with_name(input_zip.stem + suffix)
    with zipfile.ZipFile(input_zip, "r") as source, zipfile.ZipFile(output_zip, "w") as target:
        for info in source.infolist():
            payload = bytes(dll) if info.filename == DLL_NAME else source.read(info.filename)
            target.writestr(info, payload)

    report = {
        "target": "WoW Forever 1.60.1.71309 / iMorph 1.5.340 China",
        "source_zip": input_zip.name,
        "output_zip": output_zip.name,
        "source_font_file": str(font_path),
        "source_font_face_index": face_index,
        "font_subset_bytes": len(ttf_bytes),
        "font_compressed_bytes": len(compressed),
        "base85_characters": len(base85),
        "font_loader_length_unit": "base85_characters",
        "font_loader_length_value": len(base85),
        "font_codepoints": len(codepoints),
        "translated_strings": patched_strings,
        "patched_code_references": patched_refs,
        "rejected_candidate_references": rejected_refs,
        "strings_without_validated_references": no_xref,
        "protected_internal_strings_skipped": sorted(
            set(translations) & PROTECTED_INTERNAL_STRINGS
        ),
        "font_data_rva": hex(section_va + font_offset),
        "glyph_ranges_rva": hex(section_va + glyph_offset),
        "section": ".l10n",
        "diagnostic_mode": ("font_only_no_string_references" if font_only else ("translation_batch_" + translation_batch if translation_batch in ("A", "B") else "full_translation")),
        "translation_batch": translation_batch or "all",
        "translation_batch_keys": len(allowed_translation_keys),
        "runtime_tested_in_game": False
    }
    report_path = output_zip.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_zip, report


def main():
    print("iMorph Forever 1.5.340 China 简体中文补丁工具")
    if os.environ.get("IMORPH_TRANSLATION_BATCH") in ("A", "B"):
        print("诊断模式：仅翻译词条表中的一半词条，用于定位字符串引用问题。")
    print("目标客户端：WoW Forever 1.60.1.71309")
    print("字体从本机 Windows 字体目录读取，不会上传或另行分发字体文件。")
    print()
    source = locate_input_zip()
    if not source:
        print("没有选择原始 ZIP。")
        pause()
        return 2
    print("源文件：", source)
    output, report = build_patch(source)
    print()
    print("补丁已生成：", output)
    print("词条数：", report["translated_strings"])
    print("已验证并改写的代码引用：", report["patched_code_references"])
    print("保留为英文的内部字段：", len(report["protected_internal_strings_skipped"]))
    print("字体字形数：", report["font_codepoints"])
    print("字体压缩数据：", report["font_compressed_bytes"], "bytes")
    print("报告：", output.with_suffix(".report.json"))
    print()
    print("安装前请备份游戏目录中的原 iMorph.dll。将补丁 ZIP 内的文件覆盖到原 iMorph 安装目录。")
    print("目前完成了静态结构与数据回读验证，尚未在 WoW 游戏中做运行时验证。")
    pause()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print()
        print("补丁生成失败：", exc)
        traceback.print_exc()
        pause()
        raise SystemExit(1)
