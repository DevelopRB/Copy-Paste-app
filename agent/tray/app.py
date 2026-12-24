from __future__ import annotations

import logging
import threading

logger = logging.getLogger("filetrack.tray")


def make_icon_image():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (64, 64), "#0f766e")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((16, 8, 48, 56), radius=4, fill="white")
    draw.rectangle((16, 8, 48, 20), fill="#134e4a")
    return image


def open_settings(service) -> None:
    thread = threading.Thread(target=_settings_window, args=(service,), daemon=True)
    thread.start()


def _settings_window(service) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    from config.store import FolderConfig

    root = tk.Tk()
    root.title("File Tracking Agent")
    root.geometry("640x460")
    root.configure(bg="white")

    tk.Label(root, text="Server URL", bg="white").pack(anchor="w", padx=16, pady=(12, 0))
    server = tk.Entry(root)
    server.insert(0, service.config.server_url)
    server.pack(fill="x", padx=16)

    tk.Label(root, text="Monitored folders", bg="white").pack(anchor="w", padx=16, pady=(12, 0))
    listing = tk.Listbox(root, height=8)
    listing.pack(fill="both", expand=True, padx=16)

    def refresh() -> None:
        listing.delete(0, "end")
        for folder in service.config.folders:
            state = "on" if folder.enabled else "off"
            listing.insert("end", f"[{state}] {folder.printer_name}  {folder.path}")

    refresh()

    form = tk.Frame(root, bg="white")
    form.pack(fill="x", padx=16, pady=8)
    tk.Label(form, text="Printer name", bg="white").grid(row=0, column=0, sticky="w")
    printer = tk.Entry(form, width=24)
    printer.grid(row=1, column=0, padx=(0, 8))
    tk.Label(form, text="Folder", bg="white").grid(row=0, column=1, sticky="w")
    path_entry = tk.Entry(form, width=40)
    path_entry.grid(row=1, column=1, sticky="ew")
    recursive = tk.BooleanVar(value=False)
    tk.Checkbutton(form, text="Include subfolders", variable=recursive, bg="white").grid(row=2, column=0, sticky="w")

    def browse() -> None:
        chosen = filedialog.askdirectory()
        if chosen:
            path_entry.delete(0, "end")
            path_entry.insert(0, chosen)

    def add() -> None:
        if not printer.get().strip() or not path_entry.get().strip():
            messagebox.showwarning("Missing information", "Enter a printer name and a folder.")
            return
        service.config.upsert_folder(
            FolderConfig(
                path=path_entry.get().strip(),
                printer_name=printer.get().strip(),
                recursive=recursive.get(),
                enabled=True,
            )
        )
        service.config.server_url = server.get().strip() or service.config.server_url
        service.config.save()
        service.reload_watcher()
        refresh()

    def remove() -> None:
        index = listing.curselection()
        if not index:
            return
        folder = service.config.folders[index[0]]
        service.config.remove_folder(folder.path)
        service.config.save()
        service.reload_watcher()
        refresh()

    def save_server() -> None:
        service.config.server_url = server.get().strip() or service.config.server_url
        service.config.save()
        messagebox.showinfo("Saved", "Settings saved. The agent will use them immediately.")

    buttons = tk.Frame(root, bg="white")
    buttons.pack(fill="x", padx=16, pady=(0, 12))
    tk.Button(buttons, text="Browse…", command=browse).pack(side="left")
    tk.Button(buttons, text="Add folder", command=add).pack(side="left", padx=8)
    tk.Button(buttons, text="Remove", command=remove).pack(side="left")
    tk.Button(buttons, text="Save server", command=save_server).pack(side="right")
    root.mainloop()


def run_tray(service) -> None:
    try:
        import pystray
    except ImportError:
        logger.error("pystray is not installed. Run with --headless or install agent requirements.")
        service.wait_forever()
        return

    def quit_app(icon, _item) -> None:
        icon.stop()
        service.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _: f"Server: {service.connection_label}", None, enabled=False),
        pystray.MenuItem(lambda _: f"Last sync: {service.last_sync_label}", None, enabled=False),
        pystray.MenuItem(lambda _: f"Queue: {service.queue_depth}", None, enabled=False),
        pystray.MenuItem(lambda _: f"Folders: {service.folder_summary}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Settings", lambda *_: open_settings(service)),
        pystray.MenuItem("Sync now", lambda *_: service.sync_now()),
        pystray.MenuItem(
            "Start with Windows",
            lambda *_: service.toggle_startup(),
            checked=lambda _: service.config.start_with_windows,
        ),
        pystray.MenuItem("Quit", quit_app),
    )
    icon = pystray.Icon("FileTrackingAgent", make_icon_image(), "File Tracking Agent", menu)
    icon.run()
