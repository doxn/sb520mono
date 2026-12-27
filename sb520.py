#!/usr/bin/env python3
"""JetBrains Mono + Source Han Sans CN 合并为 Sb520 Mono。

宽度与轮廓策略：
  * JetBrains：常规字形 x/y 与笔画统一乘 JB_SCALE=0.96，并按控制框中心重新
    居中到 520 格；y 轴以基线 0 为缩放原点，保留基线/底部对齐关系。缩放后
    仍超过 510 的字形只做额外横向收敛。制表线、方块、Powerline、多格连字等
    依赖格距/边缘出血的字形按 520/600 做格距映射；纵向本来撑满字体度量的
    连接/铺满符号不做纵向缩小。GPOS 的 x/y 锚点随同一仿射矩阵更新。
  * 思源黑体：实例化 400/700 后不缩放轮廓，只把正步进乘 1.04，并按新增留白
    的一半平移轮廓以重新居中。500 半角增加 20，因此平移 10；1000 全角增加
    40，因此平移 20；零宽记号没有新增步进，不做平移，避免破坏其原点坐标。
  * 合并按 Unicode cmap：同一码位 JetBrains 优先；JetBrains 没有的字符使用
    思源，并保留思源 format 14 UVS 变体选择映射。JetBrains 的 GSUB/GPOS
    保留，思源自身 GSUB/GPOS/竖排表不并入。
  * Italic/BoldItalic 只使用 JetBrains 斜体；中文始终使用正立思源实例，不做
    几何倾斜。

输出四枚 RIBBI TTF，共享 nameID 1 = Sb520 Mono。
"""
from __future__ import annotations

import argparse
import hashlib
import math
import os
import sys
from collections import Counter
from pathlib import Path

from fontTools.pens.boundsPen import ControlBoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.varLib.instancer import instantiateVariableFont

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "fonts-src"
OUT_DIR = ROOT / "fonts-sb520"
CACHE_DIR = ROOT / "build-cache"
SH_PATH = SRC_DIR / "SourceHanSansCN-VF.ttf"

SOURCE_CELL = 600
TARGET_CELL = 520
K = TARGET_CELL / SOURCE_CELL          # 13/15，仅用于格距/连接符号适配
JB_SCALE = 0.96
WIDE_LIMIT = 510
FILL_TOLERANCE = 20
# 单格内的宽字符最多约 1.07 倍步进；跨格连字/拼接字形通常明显超过 1.25 倍。
MULTI_CELL_RATIO = 1.25
SH_WIDTH_SCALE = 1.04
SH_CACHE_VERSION = "sb-v2-half-delta-zero-origin"
SH_STRATEGY = (
    "instantiate-wght;adv=round(old*1.04);"
    "dx=(new_adv-old_adv)/2 when old_adv>0;dx=0 when old_adv==0;"
    "decomposed-delayed-write;empty-glyph-lsb=0-no-bounds-stats"
)
SH_CACHE_KEY = hashlib.sha256(
    (SH_CACHE_VERSION + "|" + SH_STRATEGY).encode("utf-8")
).hexdigest()[:10]
UPM = 1000

FAMILY = "Sb520 Mono"
PS_PREFIX = "Sb520Mono"

# jb 文件, 输出样式, fsSelection RIBBI, macStyle, usWeightClass, 思源字重
FACES = [
    ("JetBrainsMono-Regular.ttf", "Regular", 0x40, 0x00, 400, 400),
    ("JetBrainsMono-Bold.ttf", "Bold", 0x20, 0x01, 700, 700),
    ("JetBrainsMono-Italic.ttf", "Italic", 0x01, 0x02, 400, 400),
    ("JetBrainsMono-BoldItalic.ttf", "Bold Italic", 0x21, 0x03, 700, 700),
]
STYLE_MASK = 0x01 | 0x20 | 0x40

# 旧 hint 按 600 格生成；重绘后丢弃。hdmx/LTSH/VDMX 是旧度量的预计算表。
DROP_TABLES = ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX",
               "DSIG", "vhea", "vmtx", "VORG", "kern", "cvar")

JB_COPYRIGHT = ("Copyright 2020 The JetBrains Mono Project Authors "
                "(https://github.com/JetBrains/JetBrainsMono)")
SH_COPYRIGHT = ("© 2014-2025 Adobe (http://www.adobe.com/), "
                "with Reserved Font Name 'Source'.")
LICENSE_TEXT = (
    "This Font Software is licensed under the SIL Open Font License, "
    "Version 1.1. Portions include JetBrains Mono "
    "(Copyright 2020 The JetBrains Mono Project Authors) and Source Han Sans "
    "(Copyright 2014-2025 Adobe). The full license is provided in OFL.txt."
)


# --------------------------------------------------------------------------- #
# 思源可变字体实例化 + 扩格居中缓存（轮廓不缩放）
# --------------------------------------------------------------------------- #
def build_sh_cache(weight: int, force: bool = False) -> Path:
    CACHE_DIR.mkdir(exist_ok=True)
    source_hash = hashlib.sha256(SH_PATH.read_bytes()).hexdigest()[:12]
    scale_tag = str(int(round(SH_WIDTH_SCALE * 1000)))
    cache_path = CACHE_DIR / (
        f"sourcehan-cn-{source_hash}-wght{weight}-"
        f"w{scale_tag}-center-{SH_CACHE_KEY}.ttf"
    )
    if cache_path.exists() and not force:
        print(f"[SH {weight}] 使用缓存 {cache_path.name}", flush=True)
        return cache_path

    print(f"[SH {weight}] 实例化 wght={weight}，步进乘 {SH_WIDTH_SCALE} 并居中平移 ...",
          flush=True)
    font = TTFont(str(SH_PATH))
    instantiateVariableFont(
        font, {"wght": weight}, inplace=True, updateFontNames=False
    )
    for tag in ("fvar", "gvar", "HVAR", "VVAR", "avar", "STAT",
                "MVAR", "cvar"):
        if tag in font:
            del font[tag]

    glyph_set = font.getGlyphSet()
    order = font.getGlyphOrder()
    hmtx = font["hmtx"]
    glyf = font["glyf"]

    # 必须先基于原始 glyph_set 完成全部录制/变换，最后统一写回 glyf/hmtx；
    # 否则复合字形若引用已处理的组件，可能把组件变换两次。
    new_glyphs: dict[str, object] = {}
    new_metrics: dict[str, tuple[int, int]] = {}

    adv_max = 0
    min_lsb = 1 << 30
    min_rsb = 1 << 30
    max_extent = -(1 << 30)
    gx0 = gy0 = 1 << 30
    gx1 = gy1 = -(1 << 30)

    for name in order:
        old_adv, _old_lsb = hmtx.metrics[name]
        if old_adv > 0:
            adv = int(round(old_adv * SH_WIDTH_SCALE))
            # 500 半角增加 20 -> dx=10；1000 全角增加 40 -> dx=20。
            dx = (adv - old_adv) / 2.0
        else:
            # 零宽记号不占字格，没有“新增步进的一半”可平移；其坐标原点
            # 必须保留，GPOS 缺失时也不能人为右移到全角/半角中心。
            adv = 0
            dx = 0.0
        matrix = (1, 0, 0, 1, dx, 0)

        rec = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(rec)

        bp = ControlBoundsPen(None)
        rec.replay(TransformPen(bp, matrix))
        pen = TTGlyphPen(None)
        rec.replay(TransformPen(pen, matrix))
        glyph = pen.glyph()

        if bp.bounds is not None:
            x0, y0, x1, y1 = bp.bounds
            ix0, iy0 = int(round(x0)), int(round(y0))
            ix1, iy1 = int(round(x1)), int(round(y1))
            lsb = ix0
            rsb = adv - ix1

            min_lsb = min(min_lsb, lsb)
            min_rsb = min(min_rsb, rsb)
            max_extent = max(max_extent, lsb + (ix1 - ix0))
            gx0 = min(gx0, ix0)
            gx1 = max(gx1, ix1)
            gy0 = min(gy0, iy0)
            gy1 = max(gy1, iy1)
        else:
            # 空格等无轮廓字形的 lsb 不参与墨迹边界统计。
            lsb = 0

        new_glyphs[name] = glyph
        new_metrics[name] = (adv, lsb)
        adv_max = max(adv_max, adv)

    for name in order:
        glyf[name] = new_glyphs[name]
        hmtx.metrics[name] = new_metrics[name]

    hhea = font["hhea"]
    hhea.advanceWidthMax = adv_max
    hhea.minLeftSideBearing = min_lsb
    hhea.minRightSideBearing = min_rsb
    hhea.xMaxExtent = max_extent
    head = font["head"]
    head.xMin, head.xMax = gx0, gx1
    head.yMin, head.yMax = gy0, gy1

    font.save(str(cache_path))
    font.close()
    print(f"[SH {weight}] 缓存完成: {cache_path}", flush=True)
    return cache_path


# --------------------------------------------------------------------------- #
# JetBrains 宽度策略
# --------------------------------------------------------------------------- #
# 需要保留跨格拼接/铺满效果的符号区间。不要按 Unicode S* 类别扩大到
# +、=、$、^ 等普通数学/货币/修饰符号。
PITCH_CODEPOINT_RANGES = (
    (0x2300, 0x23FF),  # Miscellaneous Technical（键盘/电源等）
    (0x2190, 0x21FF),  # Arrows
    (0x2500, 0x257F),  # Box Drawing
    (0x2580, 0x259F),  # Block Elements
    (0x25A0, 0x25FF),  # Geometric Shapes
    (0x2700, 0x27BF),  # Dingbats
    (0x27F0, 0x27FF),  # Supplemental Arrows-A
    (0x2900, 0x297F),  # Supplemental Arrows-B
    (0x2B00, 0x2BFF),  # Miscellaneous Symbols and Arrows
    (0xE000, 0xF8FF),  # BMP Private Use Area：Powerline/图标
    (0xF0000, 0xFFFFD),
    (0x100000, 0x10FFFD),
)


def is_pitch_codepoint(cp: int) -> bool:
    return any(lo <= cp <= hi for lo, hi in PITCH_CODEPOINT_RANGES)


def is_multi_cell_outline(width: float | None, adv: int) -> bool:
    """根据实际轮廓宽度判断 GSUB 字形是否跨多个字格。

    JetBrains 的编程连字虽然可能只有一个 hmtx 步进，但其轮廓会向相邻格延伸，
    实测宽度显著大于单格；普通单格风格变体（cvXX）只在格内略微超宽。
    """
    return (
        width is not None
        and adv > 0
        and width >= adv * MULTI_CELL_RATIO
    )


def y_fills_cell(y0: float | None, y1: float | None,
                 descent: int, ascent: int) -> bool:
    return (
        y0 is not None
        and y0 <= descent + FILL_TOLERANCE
        and y1 >= ascent - FILL_TOLERANCE
    )


def needs_pitch_mapping(codepoints: set[int] | None,
                        width: float | None,
                        adv: int) -> bool:
    """判断是否使用旧格距系数 K，而非普通字形的 0.96 缩放/超宽收敛。

    两类字形保留格距映射：

    1. 已编码且属于箭头、制表线、方块、Powerline 等明确符号区间的宽字形；
    2. 无直接 Unicode 码位、但轮廓实际跨多格的 GSUB 编程连字/拼接字形。

    不能仅凭 ``.liga`` 名称、“无码位且略宽”或左右边距较小判断；否则 ``W``
    和单格 cv 风格变体会被误伤。
    """
    if width is None:
        return False
    if codepoints:
        return (
            width > WIDE_LIMIT
            and any(is_pitch_codepoint(cp) for cp in codepoints)
        )
    return is_multi_cell_outline(width, adv)


def jb_transform(name: str, adv: int, x0, x1, y0, y1,
                 grid_like: bool, fill_height: bool):
    """返回 (a,b,d,e,new_adv,mode)：x'=a*x+b，y'=d*y+e。

    正步进普通字形双向缩放 JB_SCALE，并按“新步进中心 - 缩放后控制框中心”
    重新居中；纵向以基线 0 为原点，保留基线/底部对齐关系。零宽记号不能按
    自身控制框逐个居中，否则会脱离与基础字共享的旧格坐标；它们使用旧格中心
    到新格中心的统一映射。格距连接类按 K 映射 x；纵向铺满符号保留 y 尺度。
    """
    del name
    width = None if x0 is None else x1 - x0

    if adv == SOURCE_CELL:
        new_adv = TARGET_CELL
    elif adv == 0:
        new_adv = 0
    else:
        new_adv = int(round(adv * K))

    d = 1.0 if fill_height else JB_SCALE
    e = 0.0
    yfill_tag = "+yfill" if fill_height else ""

    # 零宽组合记号：与 600 格原点/中心体系保持统一，不按自身墨迹中心居中。
    if adv == 0:
        a = JB_SCALE
        mode_x = "mark"
        if width is not None and width * JB_SCALE > WIDE_LIMIT:
            a = WIDE_LIMIT / width
            mode_x = "cap-mark"
        b = TARGET_CELL / 2.0 - a * (SOURCE_CELL / 2.0)
        return a, b, d, e, new_adv, mode_x + yfill_tag

    if grid_like:
        a, b = K, 0.0
        mode_x = "pitch"
        if adv != SOURCE_CELL:
            mode_x += "-otheradv"
        return a, b, d, e, new_adv, mode_x + yfill_tag

    # 空轮廓没有可居中的控制框；b 不影响轮廓，仅保持矩阵定义完整。
    cx = SOURCE_CELL / 2.0 if x0 is None else (x0 + x1) / 2.0
    target_center = new_adv / 2.0 if new_adv > 0 else TARGET_CELL / 2.0
    a = JB_SCALE
    if width is not None and width * JB_SCALE > WIDE_LIMIT:
        # 缩放后仍超过 510：以自身中心为基准做额外横向收敛。
        a = WIDE_LIMIT / width
        mode_x = "cap"
    else:
        mode_x = "scale"
    if adv != SOURCE_CELL:
        mode_x += "-otheradv"
    b = target_center - a * cx
    return a, b, d, e, new_adv, mode_x + yfill_tag


def transform_anchor(anchor, a: float, b: float,
                     d: float, e: float) -> bool:
    if anchor is None:
        return False
    x = getattr(anchor, "XCoordinate", None)
    if isinstance(x, (int, float)):
        anchor.XCoordinate = int(round(a * x + b))
    y = getattr(anchor, "YCoordinate", None)
    if isinstance(y, (int, float)):
        anchor.YCoordinate = int(round(d * y + e))
    return True


def transform_gpos(gpos, affines: dict[str, tuple[float, float]]) -> int:
    """按锚点所属字形的仿射变换更新 MarkBase/MarkLig/MarkMark/Cursive 锚点。"""
    count = 0
    if gpos is None:
        return 0

    def ab(glyph_name: str):
        if glyph_name not in affines:
            raise KeyError(f"GPOS 引用了未计算变换的字形: {glyph_name}")
        return affines[glyph_name]

    def anchors_for_coverage(coverage, records, anchor_attrs):
        nonlocal count
        if not coverage or records is None:
            return
        for glyph_name, record in zip(coverage.glyphs, records):
            a, b, d, e = ab(glyph_name)
            for attr in anchor_attrs:
                anchor_or_list = getattr(record, attr, None)
                if anchor_or_list is None:
                    continue
                anchors = (anchor_or_list if isinstance(anchor_or_list, list)
                           else [anchor_or_list])
                for anchor in anchors:
                    if transform_anchor(anchor, a, b, d, e):
                        count += 1

    lookup_list = gpos.table.LookupList
    if not lookup_list or not lookup_list.Lookup:
        return 0

    for lookup in lookup_list.Lookup:
        for raw_st in lookup.SubTable:
            # ExtensionPos(type 9) 只是包装层，解包后按真实类型处理。
            if lookup.LookupType == 9 or hasattr(raw_st, "ExtSubTable"):
                lookup_type = getattr(raw_st, "ExtensionLookupType", None)
                st = getattr(raw_st, "ExtSubTable", None)
                if st is None:
                    continue
            else:
                lookup_type = lookup.LookupType
                st = raw_st

            if lookup_type in (1, 2):
                # 当前 JetBrains 静态字体不含 SinglePos/PairPos；若未来上游
                # 引入，需要按 ValueRecord 所属字形和 advance 语义单独实现，
                # 不能静默保留旧坐标。
                raise NotImplementedError(
                    f"暂不支持 GPOS LookupType {lookup_type} 的水平 ValueRecord"
                )

            if lookup_type == 3:  # CursivePos
                cov = getattr(st, "Coverage", None)
                records = getattr(st, "EntryExitRecord", None)
                if cov and records:
                    for glyph_name, rec in zip(cov.glyphs, records):
                        a, b, d, e = ab(glyph_name)
                        count += int(transform_anchor(
                            rec.EntryAnchor, a, b, d, e))
                        count += int(transform_anchor(
                            rec.ExitAnchor, a, b, d, e))

            elif lookup_type == 4:  # MarkBasePos
                anchors_for_coverage(
                    getattr(st, "MarkCoverage", None),
                    getattr(st, "MarkArray", None).MarkRecord
                    if getattr(st, "MarkArray", None) else None,
                    ("MarkAnchor",),
                )
                base_array = getattr(st, "BaseArray", None)
                anchors_for_coverage(
                    getattr(st, "BaseCoverage", None),
                    getattr(base_array, "BaseRecord", None),
                    ("BaseAnchor",),
                )

            elif lookup_type == 5:  # MarkLigPos
                anchors_for_coverage(
                    getattr(st, "MarkCoverage", None),
                    getattr(st, "MarkArray", None).MarkRecord
                    if getattr(st, "MarkArray", None) else None,
                    ("MarkAnchor",),
                )
                lig_array = getattr(st, "LigatureArray", None)
                lig_cov = getattr(st, "LigatureCoverage", None)
                if lig_cov and lig_array:
                    for glyph_name, attach in zip(
                            lig_cov.glyphs, lig_array.LigatureAttach):
                        a, b, d, e = ab(glyph_name)
                        for component in attach.ComponentRecord:
                            for anc in component.LigatureAnchor:
                                if transform_anchor(anc, a, b, d, e):
                                    count += 1

            elif lookup_type == 6:  # MarkMarkPos
                m1_array = getattr(st, "Mark1Array", None)
                anchors_for_coverage(
                    getattr(st, "Mark1Coverage", None),
                    getattr(m1_array, "MarkRecord", None)
                    if m1_array else None,
                    ("MarkAnchor",),
                )
                m2_array = getattr(st, "Mark2Array", None)
                anchors_for_coverage(
                    getattr(st, "Mark2Coverage", None),
                    getattr(m2_array, "Mark2Record", None)
                    if m2_array else None,
                    ("Mark2Anchor",),
                )
            # Type 7/8 是 Context/ChainedContext 引用容器，本身不含需缩放的
            # 绝对锚点；被引用的具体 lookup 会在各自循环中处理。
    return count


def recalc_simple_maxp(font: TTFont) -> None:
    """重算 maxp 轮廓极值。本流程已把复合字形全部分解为简单字形。"""
    glyf = font["glyf"]
    order = font.getGlyphOrder()
    max_points = 0
    max_contours = 0
    for name in order:
        glyph = glyf[name]
        if glyph.isComposite():
            raise AssertionError(f"未分解的复合字形: {name}")
        if glyph.numberOfContours > 0:
            max_points = max(max_points, len(glyph.coordinates))
            max_contours = max(max_contours, glyph.numberOfContours)

    maxp = font["maxp"]
    maxp.numGlyphs = len(order)
    maxp.maxPoints = max_points
    maxp.maxContours = max_contours
    maxp.maxCompositePoints = 0
    maxp.maxCompositeContours = 0
    maxp.maxComponentElements = 0
    maxp.maxComponentDepth = 0


# --------------------------------------------------------------------------- #
# 单枚字体构建
# --------------------------------------------------------------------------- #
def build_face(jb_name: str, style: str, fs_style: int, mac_style: int,
               weight: int, sh_cache: Path, out_path: Path) -> dict:
    print(f"\n=== {out_path.name} ===", flush=True)
    font = TTFont(str(SRC_DIR / jb_name))
    font.recalcTimestamp = False

    glyph_set = font.getGlyphSet()
    glyf = font["glyf"]
    hmtx = font["hmtx"]
    order = font.getGlyphOrder()
    jb_glyph_count = len(order)
    source_italic_angle = font["post"].italicAngle
    src_hhea_ascent = font["hhea"].ascent
    src_hhea_descent = font["hhea"].descent
    src_typo_ascent = font["OS/2"].sTypoAscender
    src_typo_descent = font["OS/2"].sTypoDescender
    src_win_ascent = font["OS/2"].usWinAscent
    src_win_descent = font["OS/2"].usWinDescent

    new_glyphs = {}
    new_metrics = {}
    affines: dict[str, tuple[float, float]] = {}
    mode_count: Counter[str] = Counter()

    source_cmap = font.getBestCmap()
    unsupported_jb_cmaps = [
        (t.platformID, t.platEncID, t.format)
        for t in font["cmap"].tables
        if t.format not in (0, 4, 6, 12, 14)
    ]
    if unsupported_jb_cmaps:
        raise NotImplementedError(
            f"JetBrains 包含未处理的 cmap 子表: {unsupported_jb_cmaps}"
        )
    glyph_codepoints: dict[str, set[int]] = {}
    for cp, glyph_name in source_cmap.items():
        glyph_codepoints.setdefault(glyph_name, set()).add(cp)

    min_lsb = 1 << 30
    min_rsb = 1 << 30
    max_extent = -(1 << 30)
    adv_max = 0
    gx0 = 1 << 30
    gx1 = -(1 << 30)
    gy0 = 1 << 30
    gy1 = -(1 << 30)

    for name in order:
        old_adv, _old_lsb = hmtx.metrics[name]
        cbp = ControlBoundsPen(glyph_set)
        glyph_set[name].draw(cbp)
        if cbp.bounds is not None:
            x0, y0, x1, y1 = cbp.bounds
        else:
            x0 = y0 = x1 = y1 = None

        width = None if x0 is None else x1 - x0
        pitch_like = needs_pitch_mapping(
            glyph_codepoints.get(name), width, old_adv
        )
        fills_height = y_fills_cell(
            y0, y1, src_hhea_descent, src_hhea_ascent
        )

        a, b, d, e, new_adv, mode = jb_transform(
            name, old_adv, x0, x1, y0, y1,
            pitch_like, fills_height,
        )
        mode_count[mode] += 1
        affines[name] = (a, b, d, e)

        rec = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(rec)
        pen = TTGlyphPen(None)
        rec.replay(TransformPen(pen, (a, 0, 0, d, b, e)))
        glyph = pen.glyph()
        new_glyphs[name] = glyph

        adv_max = max(adv_max, new_adv)

        if x0 is None:
            # 空格等无轮廓字形没有墨迹边界；lsb 置 0，也不参与极值统计。
            new_metrics[name] = (new_adv, 0)
            continue

        tx0 = a * x0 + b
        tx1 = a * x1 + b
        ty0 = d * y0 + e
        ty1 = d * y1 + e
        lsb = int(round(tx0))
        ix0, ix1 = int(round(tx0)), int(round(tx1))
        iy0, iy1 = int(round(ty0)), int(round(ty1))

        new_metrics[name] = (new_adv, lsb)
        rsb = new_adv - ix1
        min_lsb = min(min_lsb, lsb)
        min_rsb = min(min_rsb, rsb)
        max_extent = max(max_extent, lsb + (ix1 - ix0))
        gx0 = min(gx0, ix0)
        gx1 = max(gx1, ix1)
        gy0 = min(gy0, iy0)
        gy1 = max(gy1, iy1)

    # 统一写回，避免复合字形引用到变换后的子字形。
    for name in order:
        glyf[name] = new_glyphs[name]
        hmtx.metrics[name] = new_metrics[name]

    anchor_count = transform_gpos(font.get("GPOS"), affines)

    # ---------------- 合并思源 ---------------- #
    sh = TTFont(str(sh_cache))
    sh_order = sh.getGlyphOrder()
    sh_glyf = sh["glyf"]
    sh_hmtx = sh["hmtx"]
    sh_cmap = sh.getBestCmap()
    unsupported_sh_cmaps = [
        (t.platformID, t.platEncID, t.format)
        for t in sh["cmap"].tables
        if t.format not in (0, 4, 6, 12, 14)
    ]
    if unsupported_sh_cmaps:
        raise NotImplementedError(
            f"思源包含未处理的 cmap 子表: {unsupported_sh_cmaps}"
        )

    jb_name_set = set(order)
    sh_prefix = "sh"
    if any(f"{sh_prefix}{i:05d}" in jb_name_set
           for i in range(len(sh_order))):
        sh_prefix = "shmrg"
    if any(f"{sh_prefix}{i:05d}" in jb_name_set
           for i in range(len(sh_order))):
        raise RuntimeError("无法生成不冲突的思源字形名前缀")
    sh_new_names = [f"{sh_prefix}{i:05d}" for i in range(len(sh_order))]
    sh_name_map = dict(zip(sh_order, sh_new_names))

    merged_order = list(order) + sh_new_names
    for old_name, new_name in zip(sh_order, sh_new_names):
        glyf[new_name] = sh_glyf[old_name]
        adv, lsb = sh_hmtx.metrics[old_name]
        hmtx.metrics[new_name] = (adv, lsb)
        adv_max = max(adv_max, adv)

        g = sh_glyf[old_name]
        if (g.numberOfContours == 0 or not hasattr(g, "xMin")
                or g.xMin is None):
            # 空轮廓不参与边界极值；lsb 已在思源缓存阶段规范为 0。
            continue

        x0, x1, y0, y1 = g.xMin, g.xMax, g.yMin, g.yMax
        rsb = adv - x1
        min_lsb = min(min_lsb, lsb)
        min_rsb = min(min_rsb, rsb)
        max_extent = max(max_extent, lsb + (x1 - x0))
        gx0 = min(gx0, x0)
        gx1 = max(gx1, x1)
        gy0 = min(gy0, y0)
        gy1 = max(gy1, y1)

    jb_cmap = dict(source_cmap)
    merged_cmap = dict(jb_cmap)
    sh_added = 0
    for cp, old_glyph in sh_cmap.items():
        if cp not in merged_cmap:
            merged_cmap[cp] = sh_name_map[old_glyph]
            sh_added += 1

    # 保留思源 UVS(format 14)。JetBrains 已覆盖的基础码位不通过显式 UVS
    # 字形映射重新引入思源字形；仅保留 JetBrains 缺失基础字符的变体序列。
    uvs_dict: dict[int, list[tuple[int, str | None]]] = {}
    for subtable in sh["cmap"].tables:
        if subtable.format != 14:
            continue
        for selector, entries in subtable.uvsDict.items():
            merged_entries: list[tuple[int, str | None]] = []
            for base_cp, glyph_name in entries:
                if base_cp in jb_cmap and glyph_name is not None:
                    continue
                if glyph_name is None:
                    mapped_name = None
                else:
                    mapped_name = sh_name_map.get(glyph_name)
                    if mapped_name is None:
                        raise KeyError(f"UVS 引用未知思源字形: {glyph_name}")
                merged_entries.append((base_cp, mapped_name))
            if merged_entries:
                uvs_dict[selector] = merged_entries

    font.setGlyphOrder(merged_order)
    glyf.glyphOrder = merged_order

    # 重建 Unicode cmap：Windows platform 3 + Unicode platform 0，
    # 每个平台均提供 BMP format 4 和全平面 format 12。
    cmap_table = font["cmap"]
    bmp_cmap = {cp: g for cp, g in merged_cmap.items() if cp <= 0xFFFF}

    def make_cmap(fmt: int, platform_id: int, encoding_id: int,
                  mapping: dict):
        subtable = CmapSubtable.newSubtable(fmt)
        subtable.platformID = platform_id
        subtable.platEncID = encoding_id
        subtable.language = 0
        subtable.cmap = mapping
        return subtable

    cmap_tables = [
        make_cmap(4, 3, 1, bmp_cmap),
        make_cmap(12, 3, 10, dict(merged_cmap)),
        make_cmap(4, 0, 3, dict(bmp_cmap)),
        make_cmap(12, 0, 4, dict(merged_cmap)),
    ]
    if uvs_dict:
        uvs_table = CmapSubtable.newSubtable(14)
        uvs_table.platformID = 0
        uvs_table.platEncID = 5
        uvs_table.language = 0
        uvs_table.cmap = {}  # format14 的基础映射为空，变体数据在 uvsDict
        uvs_table.uvsDict = uvs_dict
        cmap_tables.append(uvs_table)
    cmap_table.tables = cmap_tables

    # ---------------- 全局度量 ---------------- #
    hhea = font["hhea"]
    hhea.advanceWidthMax = adv_max
    hhea.minLeftSideBearing = min_lsb
    hhea.minRightSideBearing = min_rsb
    hhea.xMaxExtent = max_extent
    # 两套字体垂直度量取并集；思源本版不做纵向缩放。
    sh_hhea = sh["hhea"]
    sh_os2 = sh["OS/2"]
    hhea.ascent = max(
        round(src_hhea_ascent * JB_SCALE), sh_hhea.ascent
    )
    hhea.descent = min(
        round(src_hhea_descent * JB_SCALE), sh_hhea.descent
    )
    hhea.lineGap = 0

    head = font["head"]
    head.fontRevision = 1.002
    head.xMin = gx0
    head.xMax = gx1
    head.yMin = gy0
    head.yMax = gy1

    os2 = font["OS/2"]
    os2.usWeightClass = weight
    os2.fsSelection = (os2.fsSelection & ~STYLE_MASK) | fs_style
    os2.sTypoAscender = max(
        round(src_typo_ascent * JB_SCALE), sh_os2.sTypoAscender
    )
    os2.sTypoDescender = min(
        round(src_typo_descent * JB_SCALE), sh_os2.sTypoDescender
    )
    os2.sTypoLineGap = 0
    os2.usWinAscent = max(
        round(src_win_ascent * JB_SCALE), sh_os2.usWinAscent
    )
    os2.usWinDescent = max(
        round(src_win_descent * JB_SCALE), sh_os2.usWinDescent
    )
    # CJK 全角字形占多数，全量平均会接近 1040；代码字体按 ASCII 字符的
    # 最终步进声明 xAvgCharWidth，避免 IDE 的 GDI/DBCS 兼容度量异常。
    ascii_widths = [
        hmtx.metrics[merged_cmap[cp]][0]
        for cp in range(0x20, 0x7F)
        if cp in merged_cmap
    ]
    os2.xAvgCharWidth = round(sum(ascii_widths) / len(ascii_widths))
    bmp_codepoints = [cp for cp in merged_cmap if cp <= 0xFFFF]
    os2.usFirstCharIndex = min(bmp_codepoints)
    os2.usLastCharIndex = (
        0xFFFF if any(cp > 0xFFFF for cp in merged_cmap)
        else max(bmp_codepoints)
    )
    try:
        os2.recalcUnicodeRanges(font)
        os2.recalcCodePageRanges(font)
    except Exception as exc:  # 范围字段不影响字形正确性
        print(f"[warn] OS/2 range recalc skipped: {exc}", flush=True)

    head.macStyle = mac_style

    post = font["post"]
    post.formatType = 3.0
    # 代码主字符集为固定 520 半角格，中文为 1040 双格，零宽 mark 不占列；
    # 保留编程字体的 fixed-pitch 标识。少量思源回退比例字符不参与代码网格。
    post.isFixedPitch = 1
    if "Italic" in style:
        post.italicAngle = source_italic_angle
    else:
        post.italicAngle = 0.0

    for tag in DROP_TABLES:
        if tag in font:
            del font[tag]

    recalc_simple_maxp(font)

    # ---------------- 命名 ---------------- #
    ps_name = f"{PS_PREFIX}-{style.replace(' ', '')}"
    full_name = f"{FAMILY} {style}"
    name_table = font["name"]
    # 清空源字体全部 name 记录，避免其他 langID/platform 残留 JetBrains 名称。
    name_table.names = []

    def set_name(nid: int, value: str):
        name_table.setName(value, nid, 3, 1, 0x409)
        name_table.setName(value, nid, 1, 0, 0)

    set_name(0, JB_COPYRIGHT + "\n" + SH_COPYRIGHT)
    set_name(1, FAMILY)
    set_name(2, style)
    set_name(3, f"1.002;{ps_name}")
    set_name(4, full_name)
    set_name(5, "Version 1.002")
    set_name(6, ps_name)
    set_name(13, LICENSE_TEXT)
    set_name(14, "https://openfontlicense.org/")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(out_path))
    font.close()
    sh.close()

    return {
        "ps": ps_name,
        "jb_glyphs": jb_glyph_count,
        "sh_glyphs": len(sh_order),
        "sh_added_cmap": sh_added,
        "cmap": len(merged_cmap),
        "anchors": anchor_count,
        "adv_max": adv_max,
        "modes": dict(mode_count),
    }


def verify(path: Path, jb_src: Path, style: str, fs_style: int,
           mac_style: int, weight: int, sh_cache: Path,
           expect_cjk_same_as: Path | None = None) -> None:
    f = TTFont(str(path))
    jb = TTFont(str(jb_src))
    sh = TTFont(str(sh_cache))
    nm = f["name"]
    assert nm.getDebugName(1) == FAMILY
    assert nm.getDebugName(2) == style
    assert nm.getDebugName(6) == path.stem
    assert (f["OS/2"].fsSelection & STYLE_MASK) == fs_style
    assert f["head"].macStyle == mac_style
    assert f["OS/2"].usWeightClass == weight
    assert f["post"].isFixedPitch == 1
    for dropped in ("fvar", "gvar", "kern", "hdmx", "DSIG", "fpgm", "prep"):
        assert dropped not in f, dropped
    if "Italic" in style:
        assert abs(f["post"].italicAngle - jb["post"].italicAngle) < 0.01
    else:
        assert f["post"].italicAngle == 0.0
    copyright_text = nm.getDebugName(0) or ""
    assert "JetBrains Mono Project Authors" in copyright_text
    assert "Adobe" in copyright_text and "Source" in copyright_text
    assert "Source Han Sans" in (nm.getDebugName(13) or "")

    # 所有面向用户的家族/样式/PS 名称均不得残留旧家族名。
    allowed_name_ids = {0, 1, 2, 3, 4, 5, 6, 13, 14}
    for record in nm.names:
        assert record.nameID in allowed_name_ids, (
            record.nameID, record.toUnicode()
        )
        if record.nameID in {1, 2, 3, 4, 6, 16, 17}:
            text = record.toUnicode()
            assert "JetBrains Mono" not in text, (record.nameID, text)
            assert "Source Han" not in text, (record.nameID, text)

    # 符号分类不能把普通数学/货币/修饰符号归入连接符号。
    for cp in (0x2B, 0x3D, 0x24, 0x5E):  # + = $ ^
        assert not is_pitch_codepoint(cp), hex(cp)
    for cp in (0x2194, 0x2550, 0xE0B0):
        assert is_pitch_codepoint(cp), hex(cp)

    cmap = f.getBestCmap()
    jb_cmap = jb.getBestCmap()
    hmtx = f["hmtx"].metrics
    # ASCII 由 JetBrains 覆盖：GID 与源字体一致，单格步进 520。
    for cp in (0x20, 0x41, 0x61, 0x30):
        g = cmap[cp]
        assert f.getGlyphID(g) == jb.getGlyphID(jb_cmap[cp]), hex(cp)
        assert hmtx[g][0] == 520, (hex(cp), hmtx[g])
    # 中文由思源提供，GID 位于 JetBrains 字形之后，全角步进 1040。
    zhong = cmap[0x4E2D]
    assert f.getGlyphID(zhong) >= jb["maxp"].numGlyphs
    assert hmtx[zhong][0] == 1040, hmtx[zhong]

    glyf = f["glyf"]
    out_glyph_set = f.getGlyphSet()

    # 抽样验证 JB 变换；期望值直接调用构建使用的同一分类/变换函数，
    # 并使用与构建一致的 ControlBoundsPen，而不是 glyf 控制点表头极值。
    jb_glyph_set = jb.getGlyphSet()
    jb_hhea = jb["hhea"]
    jb_glyph_codepoints: dict[str, set[int]] = {}
    for cp, glyph_name in jb_cmap.items():
        jb_glyph_codepoints.setdefault(glyph_name, set()).add(cp)

    def expected_jb_geometry(cp: int):
        glyph_name = jb_cmap[cp]
        adv = jb["hmtx"][glyph_name][0]
        pen = ControlBoundsPen(jb_glyph_set)
        jb_glyph_set[glyph_name].draw(pen)
        if pen.bounds is None:
            x0 = y0 = x1 = y1 = None
        else:
            x0, y0, x1, y1 = pen.bounds
        width = None if x0 is None else x1 - x0
        grid_like = needs_pitch_mapping(
            jb_glyph_codepoints.get(glyph_name), width, adv
        )
        fills_height = y_fills_cell(
            y0, y1, jb_hhea.descent, jb_hhea.ascent
        )
        transform = jb_transform(
            glyph_name, adv, x0, x1, y0, y1,
            grid_like, fills_height,
        )
        return (x0, y0, x1, y1), transform

    def expected_jb_transform(cp: int):
        return expected_jb_geometry(cp)[1]

    for cp in (0x21, 0x57, 0x300, 0x2550, 0x2502, 0x2194, 0xE0B0):
        if cp not in jb_cmap or cp not in cmap:
            continue
        out_name = cmap[cp]
        src_bounds, tf = expected_jb_geometry(cp)
        a, tx, d, ty, expected_adv, mode = tf
        assert hmtx[out_name][0] == expected_adv, (
            hex(cp), hmtx[out_name][0], expected_adv
        )

        out_pen = ControlBoundsPen(out_glyph_set)
        out_glyph_set[out_name].draw(out_pen)
        if src_bounds[0] is None:
            assert out_pen.bounds is None, hex(cp)
            continue

        assert out_pen.bounds is not None, hex(cp)
        ex0 = a * src_bounds[0] + tx
        ey0 = d * src_bounds[1] + ty
        ex1 = a * src_bounds[2] + tx
        ey1 = d * src_bounds[3] + ty
        for got, expect, label in (
            (out_pen.bounds[0], ex0, "xMin"),
            (out_pen.bounds[1], ey0, "yMin"),
            (out_pen.bounds[2], ex1, "xMax"),
            (out_pen.bounds[3], ey1, "yMax"),
        ):
            assert abs(got - expect) <= 3, (
                hex(cp), label, got, expect, mode
            )

    # 普通宽字母 W 不应因边距小而被误判为格距连接符号。
    if 0x57 in jb_cmap:
        assert "pitch" not in expected_jb_transform(0x57)[5]
    if 0x2550 in jb_cmap:
        assert "pitch" in expected_jb_transform(0x2550)[5]

    # 所有 hmtx lsb 与 glyf.xMin 对齐（允许取整 1 单位）。
    bad = 0
    for gname in f.getGlyphOrder():
        g = glyf[gname]
        if g.numberOfContours == 0 or not hasattr(g, "xMin"):
            continue
        lsb = hmtx[gname][1]
        if abs(lsb - g.xMin) > 1:
            bad += 1
    assert bad == 0, f"{bad} 个字形 lsb/xMin 不一致"

    nonempty_lsbs = [
        hmtx[gname][1]
        for gname in f.getGlyphOrder()
        if glyf[gname].numberOfContours > 0
        and hasattr(glyf[gname], "xMin")
        and glyf[gname].xMin is not None
    ]
    assert f["hhea"].minLeftSideBearing == min(nonempty_lsbs)

    # 无轮廓空格不保留平移后的 lsb，也不拉低最小 lsb 统计。
    assert hmtx[cmap[0x20]][1] == 0

    # Windows + Unicode cmap 子表均存在。
    cmap_ids = {
        (t.platformID, t.platEncID, t.format) for t in f["cmap"].tables
    }
    for expected in (
        (3, 1, 4), (3, 10, 12), (0, 3, 4), (0, 4, 12), (0, 5, 14),
    ):
        assert expected in cmap_ids, expected

    uvs_subtables = [t for t in f["cmap"].tables if t.format == 14]
    assert len(uvs_subtables) == 1 and uvs_subtables[0].uvsDict

    # OS/2 首末字符索引随合并后的 cmap 更新。
    bmp_cps = [cp for cp in cmap if cp <= 0xFFFF]
    assert f["OS/2"].usFirstCharIndex == min(bmp_cps)
    expected_last = (
        0xFFFF if any(cp > 0xFFFF for cp in cmap) else max(bmp_cps)
    )
    assert f["OS/2"].usLastCharIndex == expected_last

    ascii_widths = [
        hmtx[cmap[cp]][0]
        for cp in range(0x20, 0x7F)
        if cp in cmap
    ]
    expected_avg = round(sum(ascii_widths) / len(ascii_widths))
    assert f["OS/2"].xAvgCharWidth == expected_avg == TARGET_CELL

    # maxp 极值与分解后的简单字形一致。
    max_points = max_contours = 0
    for gname in f.getGlyphOrder():
        g = glyf[gname]
        assert not g.isComposite(), gname
        if g.numberOfContours > 0:
            max_points = max(max_points, len(g.coordinates))
            max_contours = max(max_contours, g.numberOfContours)
    assert f["maxp"].maxPoints == max_points
    assert f["maxp"].maxContours == max_contours
    assert f["maxp"].maxCompositePoints == 0
    assert f["maxp"].numGlyphs == len(f.getGlyphOrder())

    # 当前 GPOS 仅包含 MarkBase/MarkLig/MarkMark；ExtensionPos(type 9)
    # 需解包后检查真实 lookup 类型。
    gpos_types = set()
    for lk in f["GPOS"].table.LookupList.Lookup:
        if lk.LookupType == 9:
            for st in lk.SubTable:
                gpos_types.add(st.ExtensionLookupType)
        else:
            gpos_types.add(lk.LookupType)
    assert gpos_types <= {4, 5, 6}, gpos_types

    # 数值抽查零宽记号与基础字的 GPOS 锚点使用各自仿射更新。
    if 0x300 in jb_cmap and 0x41 in jb_cmap:
        mark_name = jb_cmap[0x300]
        base_name = jb_cmap[0x41]
        mark_tf = expected_jb_transform(0x300)
        base_tf = expected_jb_transform(0x41)
        anchor_checks = 0
        src_lookups = jb["GPOS"].table.LookupList.Lookup
        out_lookups = f["GPOS"].table.LookupList.Lookup
        for lk_s, lk_o in zip(src_lookups, out_lookups):
            if lk_s.LookupType != 4:
                continue
            for st_s, st_o in zip(lk_s.SubTable, lk_o.SubTable):
                if (mark_name not in st_s.MarkCoverage.glyphs or
                        base_name not in st_s.BaseCoverage.glyphs):
                    continue
                mi = st_s.MarkCoverage.glyphs.index(mark_name)
                bi = st_s.BaseCoverage.glyphs.index(base_name)
                mark_record_s = st_s.MarkArray.MarkRecord[mi]
                mark_record_o = st_o.MarkArray.MarkRecord[mi]
                mark_class = mark_record_s.Class
                base_anchor_s = (
                    st_s.BaseArray.BaseRecord[bi]
                    .BaseAnchor[mark_class]
                )
                base_anchor_o = (
                    st_o.BaseArray.BaseRecord[bi]
                    .BaseAnchor[mark_class]
                )
                anchor_pairs = (
                    (mark_record_s.MarkAnchor,
                     mark_record_o.MarkAnchor, mark_tf),
                    (base_anchor_s, base_anchor_o, base_tf),
                )
                for anc_s, anc_o, tf in anchor_pairs:
                    ax, bx, dx, ex = tf[0], tf[1], tf[2], tf[3]
                    assert abs(
                        anc_o.XCoordinate -
                        round(ax * anc_s.XCoordinate + bx)
                    ) <= 1
                    assert abs(
                        anc_o.YCoordinate -
                        round(dx * anc_s.YCoordinate + ex)
                    ) <= 1
                    anchor_checks += 1
        assert anchor_checks >= 2, anchor_checks

    # 思源轮廓必须与“仅平移/扩格”缓存逐点一致，防止合并阶段二次变换。
    sh_cmap = sh.getBestCmap()
    sh_glyf = sh["glyf"]
    sh_hmtx = sh["hmtx"].metrics
    for cp in (0x4E2D, 0x3042, 0xFF01):
        if cp in cmap and cp in sh_cmap:
            assert hmtx[cmap[cp]][0] == sh_hmtx[sh_cmap[cp]][0]
            out_coords = list(glyf[cmap[cp]].coordinates)
            sh_coords = list(sh_glyf[sh_cmap[cp]].coordinates)
            assert out_coords == sh_coords, hex(cp)

    # 思源独有零宽记号必须保持原坐标，不做新增步进平移。
    # JetBrains 优先：若 JB 也覆盖该码位，不能拿思源字形坐标要求输出一致。
    jb_glyph_count = jb["maxp"].numGlyphs
    for cp in (0x20DD, 0x20DE, 0x3099, 0x309A):
        if cp in jb_cmap or cp not in sh_cmap or cp not in cmap:
            continue
        out_name = cmap[cp]
        src_name = sh_cmap[cp]
        assert f.getGlyphID(out_name) >= jb_glyph_count, hex(cp)
        assert hmtx[out_name][0] == 0, hex(cp)
        assert hmtx[out_name][1] == sh_hmtx[src_name][1]
        assert list(glyf[out_name].coordinates) == list(
            sh_glyf[src_name].coordinates
        ), hex(cp)

    # 500 半角扩为 520；1000 全角扩为 1040。
    assert any(adv == 520 for adv, _ in sh_hmtx.values())
    assert hmtx[zhong][0] == 1040
    sh.close()

    dist = Counter(a[0] for a in hmtx.values())
    print(f"    verify OK: cmap={len(cmap)}, 中GID={f.getGlyphID(zhong)}/1040, "
          f"maxPts={max_points}, 步进Top={dist.most_common(5)}", flush=True)
    f.close()
    jb.close()

    if expect_cjk_same_as is not None:
        a = TTFont(str(path))
        b = TTFont(str(expect_cjk_same_as))
        ca = a.getBestCmap()[0x4E2D]
        cb = b.getBestCmap()[0x4E2D]
        ga = a["glyf"][ca]
        gb = b["glyf"][cb]
        assert list(ga.coordinates) == list(gb.coordinates), \
            "斜体中的中文字形被倾斜/修改"
        a.close()
        b.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild-sh-cache", action="store_true")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR,
                    help="输出目录（默认 fonts-sb520）")
    args = ap.parse_args()
    out_dir = args.out_dir

    caches = {
        400: build_sh_cache(400, args.rebuild_sh_cache),
        700: build_sh_cache(700, args.rebuild_sh_cache),
    }

    outputs: list[tuple[Path, Path, str, int, int, int, Path]] = []
    for jb_file, style, fs_style, mac_style, weight, sh_weight in FACES:
        out = out_dir / f"{PS_PREFIX}-{style.replace(' ', '')}.ttf"
        info = build_face(
            jb_file, style, fs_style, mac_style, weight,
            caches[sh_weight], out,
        )
        print(f"    字形 JB={info['jb_glyphs']} + SH={info['sh_glyphs']}, "
              f"新增cmap={info['sh_added_cmap']}, 总cmap={info['cmap']}, "
              f"GPOS锚点={info['anchors']}, maxAdv={info['adv_max']}, "
              f"JB变换={info['modes']}",
              flush=True)
        outputs.append((out, SRC_DIR / jb_file, style, fs_style,
                        mac_style, weight, caches[sh_weight]))

    counterparts = {
        "Italic": out_dir / f"{PS_PREFIX}-Regular.ttf",
        "Bold Italic": out_dir / f"{PS_PREFIX}-Bold.ttf",
    }
    for out, jb_src, style, fs, mac, wt, sh_cache in outputs:
        verify(out, jb_src, style, fs, mac, wt, sh_cache,
               counterparts.get(style))

    print(f"\n完成: {out_dir}", flush=True)


if __name__ == "__main__":
    main()
