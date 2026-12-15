"""Player names from the Tab scoreboard, read with Windows' own text recognition (Windows.Media.Ocr).

Only the name column of the screenshot the app already took is read. Optional: when the Windows OCR
packages or an OCR language aren't available, names are simply left out.
"""
from __future__ import annotations

import asyncio
import sys

_engine = None
_failed = False


def available() -> bool:
    if not sys.platform.startswith("win") or _failed:
        return False
    try:
        import winrt.windows.media.ocr  # noqa: F401
        return True
    except Exception:
        return False


async def _read_one(png: bytes) -> str:
    global _engine
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    if _engine is None:
        _engine = OcrEngine.try_create_from_user_profile_languages()
        if _engine is None:
            raise RuntimeError("no OCR language installed")
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await _engine.recognize_async(bitmap)
    return " ".join(line.text for line in result.lines).strip()


def read_names(pngs: list[bytes]) -> list[str]:
    """Text in each picture (one player name each). Empty strings when OCR isn't available."""
    global _failed
    if not available():
        return [""] * len(pngs)

    async def run():
        return [await _read_one(p) if p else "" for p in pngs]

    try:
        return asyncio.run(run())
    except Exception:
        _failed = True
        return [""] * len(pngs)


def same_name(a: str, b: str) -> bool:
    """OCR-tolerant comparison: case, spaces and the usual l/1/I, O/0 mix-ups don't matter."""
    norm = lambda s: s.lower().replace(" ", "").translate(str.maketrans("1i0", "llo"))
    return bool(a and b) and norm(a) == norm(b)
