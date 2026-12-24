from __future__ import annotations

import webbrowser

_icon = None


def notify(message: str) -> None:
    if _icon is not None:
        _icon.notify(message, "File Tracking")


def run_tray() -> None:
    global _icon
    import pystray
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (64, 64), "#0f766e")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((16, 8, 48, 56), radius=4, fill="white")
    draw.rectangle((16, 8, 48, 20), fill="#134e4a")

    def open_app(icon, _item) -> None:
        try:
            import os

            os.startfile("http://127.0.0.1:8000")
        except Exception:
            webbrowser.open("http://127.0.0.1:8000")

    def quit_app(icon, _item) -> None:
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open File Tracking", open_app, default=True),
        pystray.MenuItem("Quit", quit_app),
    )
    _icon = pystray.Icon("FileTrack", image, "File Tracking", menu)
    _icon.run()
