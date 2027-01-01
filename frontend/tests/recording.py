"""Optional silent Chromium capture, started only after all three logins."""

from base64 import b64decode
from pathlib import Path
from time import monotonic
from typing import Any

from playwright.sync_api import Page


class Recording:
    def __init__(self, page: Page, folder: Path):
        self.page = page
        self.folder = folder
        self.frames: list[tuple[float, bytes]] = []
        self.session = page.context.new_cdp_session(page)
        self.session.on("Page.screencastFrame", self.frame)
        self.session.send("Page.startScreencast", {"format": "jpeg", "quality": 88})

    def frame(self, event: dict[str, Any]) -> None:
        self.frames.append((monotonic(), b64decode(event["data"])))
        self.session.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    def pause(self, seconds: int = 7) -> None:
        self.page.wait_for_timeout(seconds * 1000)

    def finish(self) -> None:
        self.session.send("Page.stopScreencast")
        end = monotonic()
        self.session.detach()
        start = self.frames[0][0]
        if not 120 <= end - start <= 240:
            raise RuntimeError("Recording outside the requested duration")
        # Sample the live frames at a fixed rate, including time spent reading.
        with (self.folder / "walkthrough.mjpeg").open("wb") as output:
            index = 0
            for tick in range(round((end - start) * 8)):
                while (
                    index + 1 < len(self.frames)
                    and self.frames[index + 1][0] <= start + tick / 8
                ):
                    index += 1
                output.write(self.frames[index][1])
