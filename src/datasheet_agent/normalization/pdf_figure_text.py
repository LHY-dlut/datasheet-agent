"""读取手册图框内已有的 PDF 文字层，供图片旁的补充引用使用。"""

from __future__ import annotations

import logging
from contextlib import ExitStack
from functools import cached_property
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from datasheet_agent.domain import BoundingBox

logger = logging.getLogger(__name__)
_MAX_FIGURE_CHARS = 4_000
_MAX_PAGE_RUNS = 20_000
_MAX_PAGE_CONTENT_BYTES = 4 * 1024 * 1024


def figure_text_parts(text: str, limit: int) -> list[str]:
    """优先按 PDF 原文字串的边界切段，让订货码及其定义尽量出现在同一块。"""
    result = []
    while len(text) > limit:
        boundary = text.rfind(" | ", 0, limit + 1)
        if boundary > 0:
            result.append(text[:boundary])
            text = text[boundary + 3 :]
        else:
            result.append(text[:limit])
            text = text[limit:]
    if text:
        result.append(text)
    return result


def _glyph_widths(resource: Any) -> dict[str, float]:
    # 锁定版的 pypdf 能从字体资源解析 CID/ToUnicode；旧版无此接口时不补读。
    try:
        from pypdf._font import Font
    except ImportError:
        return {}
    font = Font.from_font_resource(resource)
    widths: dict[str, float] = {}
    for code, width in font.character_widths.items():
        if len(code) != 1 or width <= 0:
            continue
        char = font.character_map.get(code, code)
        if char == code and isinstance(font.encoding, dict):
            char = font.encoding.get(ord(code), char)
        if isinstance(char, str) and len(char) == 1:
            widths[char] = max(widths.get(char, 0), width / 1000)
    return widths


class PdfFigureText:
    def __init__(self, source: Path, stack: ExitStack) -> None:
        self.source = source
        self.stack = stack
        self._page_index = -1
        self._runs: list[tuple[float, float, float, float, str]] = []

    @cached_property
    def _reader(self) -> PdfReader | None:
        try:
            return PdfReader(self.stack.enter_context(self.source.open("rb")))
        except Exception as exc:
            logger.warning("PDF figure source unavailable: %s", type(exc).__name__)
            return None

    def text(self, page_index: int, box: BoundingBox) -> str:
        # MinerU 按页顺序输出，同页的多个图框共享一次抽取；切到下一页就释放旧结果。
        if page_index != self._page_index:
            self._page_index = page_index
            try:
                self._runs = self._page_runs(page_index, box)
            except Exception as exc:
                logger.warning(
                    "PDF figure text unavailable for page %d: %s",
                    page_index + 1,
                    type(exc).__name__,
                )
                self._runs = []
        lines = []
        size = 0
        for left, top, right, bottom, line in self._runs:
            if box.x0 <= left and right <= box.x1 and box.y0 <= top and bottom <= box.y1:
                remaining = _MAX_FIGURE_CHARS - size
                if len(line) > remaining:
                    if remaining > 0:
                        lines.append(line[:remaining])
                    lines.append("[图内文字已截断]")
                    break
                lines.append(line)
                size += len(line) + 3
        return " | ".join(lines)

    def _page_runs(
        self, index: int, box: BoundingBox
    ) -> list[tuple[float, float, float, float, str]]:
        if self._reader is None:
            return []
        page = self._reader.pages[index]
        crop = page.cropbox
        # 仅处理常规左下原点的未旋转页；两种工具可能把纸宽四舍五入到整数 pt。
        if (
            page.rotation
            or page.user_unit != 1
            or crop.left
            or crop.bottom
            or page.mediabox.left
            or page.mediabox.bottom
            or abs(float(crop.height) - box.page_height) > 1
            or abs(float(crop.width) - box.page_width) > 1
        ):
            return []
        resources = page.get("/Resources")
        objects = resources.get_object().get("/XObject") if resources else None
        # pypdf 在嵌套 Form 中回调的坐标可能是局部坐标，不能作为页面位置使用。
        if objects and any(
            obj.get_object().get("/Subtype") == "/Form" for obj in objects.get_object().values()
        ):
            return []
        # 长内容流展开为绘图操作时占用的内存更高，在文字抽取前限制解码后的字节数。
        contents = page.get_contents()
        if contents is None:
            return []
        if len(contents.get_data()) > _MAX_PAGE_CONTENT_BYTES:
            raise ValueError("figure text content stream limit")
        del contents
        runs: list[tuple[float, float, float, float, str]] = []
        font_widths: dict[int, dict[str, float]] = {}
        left_gap = right_gap = 0.0
        clipped = [False]

        def observe(op: bytes, args: list[Any], _cm: list[float], _tm: list[float]) -> None:
            nonlocal left_gap, right_gap
            # 裁剪路径中的文本可能不可见；只跳过该图形状态，Q 后恢复上层状态。
            if op == b"q":
                clipped.append(clipped[-1])
            elif op == b"Q" and len(clipped) > 1:
                clipped.pop()
            elif op in (b"W", b"W*"):
                clipped[-1] = True
            if (
                (op == b"Tz" and args[0] != 100)
                or (op in (b"Ts", b"Tr") and args[0] != 0)
                or (op in (b"Tc", b"Tw") and abs(float(args[0])) > 0.02)
            ):
                raise ValueError("unsupported PDF text positioning")
            if op == b"TJ":
                # TJ 正值向左、负值向右。保守扩大两个方向的边界，避免跨栏字串误归图。
                for offset in args[0]:
                    if isinstance(offset, (float, int)):
                        left_gap += max(float(offset), 0) / 1000
                        right_gap += max(-float(offset), 0) / 1000

        def collect(
            text: str, cm: list[float], tm: list[float], font: Any, font_size: float
        ) -> None:
            nonlocal left_gap, right_gap
            line = text.strip()
            left, right = left_gap, right_gap
            if line:
                left_gap = right_gap = 0.0
            if (
                not line
                or clipped[-1]
                or len(line.splitlines()) != 1
                or font is None
                or font.get("/Subtype") == "/Type3"
                or any(abs(v) > 1e-6 for v in (cm[1], cm[2], tm[1], tm[2]))
                or min(cm[0], cm[3], tm[0], tm[3], font_size) <= 0
            ):
                return
            if len(runs) >= _MAX_PAGE_RUNS:
                raise ValueError("figure text page limit")
            # 把基线换到 MinerU 的左上原点，再用原字体字宽估计片段末端。
            # 字库可能用自定义编码，须先映射到 Unicode，不能拿输出文本直接查 CID。
            x = tm[4] * cm[0] + cm[4]
            y = float(crop.height) - (tm[5] * cm[3] + cm[5])
            em_y = font_size * tm[3] * cm[3]
            key = id(font)
            if key not in font_widths:
                font_widths[key] = _glyph_widths(font)
            widths = font_widths[key]
            visible = text.rstrip("\r\n")
            # 未知字宽可能超过一 em；不假定其宽度，以免把图框外的字串当作图内证据。
            if any(c not in widths for c in visible):
                return
            glyph_em = sum(widths[c] for c in visible)
            em_x = font_size * tm[0] * cm[0]
            runs.append(
                (x - left * em_x, y - em_y, x + (glyph_em + right) * em_x, y + em_y * 0.2, line)
            )

        page.extract_text(visitor_operand_before=observe, visitor_text=collect)
        return runs
