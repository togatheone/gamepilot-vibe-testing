"""Optional desktop adapter. Importing this module does not require pyautogui."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any


class DesktopAdapter:
    def __init__(self, assets_dir: str | Path, confidence: float = 0.88):
        try:
            import pyautogui
        except ImportError as exc:
            raise RuntimeError("Install the desktop extra: pip install -e '.[desktop]'") from exc
        self.gui = pyautogui
        self.assets_dir = Path(assets_dir)
        self.confidence = confidence
        self.gui.FAILSAFE = True

    def locate(self, image: str) -> tuple[int, int, int, int] | None:
        path = self.assets_dir / image
        if not path.is_file():
            raise FileNotFoundError(f"Image marker not found: {path}")
        try:
            box = self.gui.locateOnScreen(str(path), confidence=self.confidence)
        except Exception as exc:
            # pyautogui raises ImageNotFoundException on some versions.
            if exc.__class__.__name__ == "ImageNotFoundException":
                return None
            raise
        return None if box is None else (box.left, box.top, box.width, box.height)

    def act(self, action: dict[str, Any]) -> None:
        kind = action["type"]
        if kind == "click":
            self.gui.click(int(action["x"]), int(action["y"]), clicks=int(action.get("clicks", 1)), interval=0.12)
        elif kind == "click_image":
            box = self.locate(action["image"])
            if box is None:
                raise RuntimeError(f"Image target is no longer visible: {action['image']}")
            x, y, width, height = box
            self.gui.click(x + width // 2, y + height // 2,
                           clicks=int(action.get("clicks", 1)), interval=0.12)
        elif kind == "press":
            self.gui.press(action["key"])
        elif kind == "hotkey":
            self.gui.hotkey(*action["keys"])
        elif kind == "move":
            self.gui.moveTo(int(action["x"]), int(action["y"]), duration=float(action.get("duration", 0.2)))
        elif kind == "scroll":
            self.gui.moveTo(int(action["x"]), int(action["y"]))
            self.gui.scroll(int(action["amount"]))
        elif kind == "wait":
            time.sleep(max(0, float(action.get("seconds", 0))))
        else:
            raise ValueError(f"Unsupported action: {kind}")

