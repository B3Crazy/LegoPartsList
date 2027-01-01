import csv
import sqlite3
import hashlib
import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont, ImageTk


# ============================================================
# KONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PARTS_DIR = BASE_DIR / "Parts"
IMAGE_DIR = BASE_DIR / "Images"
DB_FILE = BASE_DIR / "lego_inventory.db"

IMAGE_DIR.mkdir(exist_ok=True)

# ============================================================
# CSV IMPORT
# ============================================================

def load_csv(filename):
    path = PARTS_DIR / filename

    if not path.exists():
        print(f"CSV fehlt: {filename}")
        return []

    with open(path, "r", encoding="utf-8-sig",
              newline="") as file:

        sample = file.read(4096)
        file.seek(0)

        try:
            dialect = csv.Sniffer().sniff(
                sample, delimiters=",;\t"
            )
        except csv.Error:
            dialect = csv.excel

        return list(csv.DictReader(file, dialect=dialect))


def to_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return default


def to_bool(value):
    return str(value).strip().lower() in (
        "true", "1", "yes", "ja"
    )


# ============================================================
# DATENBANK
# ============================================================

def init_database():
    with sqlite3.connect(DB_FILE) as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS owned_parts (
                set_num TEXT NOT NULL,
                part_num TEXT NOT NULL,
                color_id INTEGER NOT NULL,
                is_spare INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,

                PRIMARY KEY (
                    set_num,
                    part_num,
                    color_id,
                    is_spare
                )
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS set_notes (
                set_num TEXT PRIMARY KEY,
                notes TEXT DEFAULT ''
            )
        """)


def get_owned(set_num, part_num, color_id, spare):
    with sqlite3.connect(DB_FILE) as db:

        result = db.execute("""
            SELECT quantity
            FROM owned_parts
            WHERE set_num=?
            AND part_num=?
            AND color_id=?
            AND is_spare=?
        """, (
            set_num,
            part_num,
            color_id,
            spare
        )).fetchone()

    return result[0] if result else 0


def save_owned(set_num, part_num, color_id, spare, quantity):
    with sqlite3.connect(DB_FILE) as db:

        db.execute("""
            INSERT INTO owned_parts (
                set_num,
                part_num,
                color_id,
                is_spare,
                quantity
            )
            VALUES (?, ?, ?, ?, ?)

            ON CONFLICT (
                set_num,
                part_num,
                color_id,
                is_spare
            )
            DO UPDATE SET quantity=excluded.quantity
        """, (
            set_num,
            part_num,
            color_id,
            spare,
            quantity
        ))


# ============================================================
# LEGO DATEN LADEN
# ============================================================

class LegoDatabase:

    def __init__(self):

        self.sets = load_csv("sets.csv")
        self.inventories = load_csv("inventories.csv")
        self.inventory_parts = load_csv(
            "inventory_parts.csv"
        )
        self.parts = load_csv("parts.csv")
        self.colors = load_csv("colors.csv")
        self.categories = load_csv(
            "part_categories.csv"
        )
        self.themes = load_csv("themes.csv")

        # Nachschlagetabellen erstellen

        self.parts_dict = {
            row["part_num"]: row
            for row in self.parts
        }

        self.colors_dict = {
            row["id"]: row
            for row in self.colors
        }

        self.categories_dict = {
            row["id"]: row["name"]
            for row in self.categories
        }

        self.themes_dict = {
            row["id"]: row["name"]
            for row in self.themes
        }

        # Inventare nach Setnummer sortieren

        self.inventories_dict = {}

        for inventory in self.inventories:

            self.inventories_dict.setdefault(
                inventory["set_num"], []
            ).append(inventory)

        # Teile nach Inventory-ID sortieren

        self.parts_by_inventory = {}

        for part in self.inventory_parts:

            self.parts_by_inventory.setdefault(
                part["inventory_id"], []
            ).append(part)

    # --------------------------------------------------------

    def search_sets(self, query):

        query = query.lower().strip()

        results = []

        for lego_set in self.sets:

            number = lego_set.get("set_num", "")
            name = lego_set.get("name", "")

            if (
                query in number.lower()
                or query in name.lower()
            ):
                results.append(lego_set)

        return results[:200]

    # --------------------------------------------------------

    def get_set_parts(self, set_num):

        inventories = self.inventories_dict.get(
            set_num, []
        )

        if not inventories:
            return None, []

        # Neueste Inventarversion verwenden

        inventory = max(
            inventories,
            key=lambda x: to_int(x.get("version"))
        )

        inventory_id = inventory["id"]

        raw_parts = self.parts_by_inventory.get(
            inventory_id, []
        )

        result = []

        for row in raw_parts:

            part_num = row["part_num"]
            color_id = row["color_id"]

            part = self.parts_dict.get(
                part_num, {}
            )

            color = self.colors_dict.get(
                color_id, {}
            )

            category_id = part.get(
                "part_cat_id", ""
            )

            result.append({

                "part_num": part_num,

                "name": part.get(
                    "name", "Unbekanntes Teil"
                ),

                "color_id": to_int(color_id),

                "color": color.get(
                    "name", "Unbekannte Farbe"
                ),

                "rgb": color.get("rgb", ""),

                "category": self.categories_dict.get(
                    category_id, ""
                ),

                "quantity": to_int(
                    row.get("quantity")
                ),

                "is_spare": int(
                    to_bool(row.get("is_spare"))
                ),

                "img_url": row.get(
                    "img_url", ""
                )

            })

        return inventory, result


# ============================================================
# BILDER CACHE
# ============================================================

def get_image_path(url):

    filename = hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest() + ".img"

    return IMAGE_DIR / filename


def download_image(url):

    if not url:
        return None

    path = get_image_path(url)

    # Bereits heruntergeladen?

    if path.exists():
        return path

    try:

        response = requests.get(
            url,
            timeout=20,
            headers={
                "User-Agent": "LEGO-Teilemanager/1.0"
            }
        )

        response.raise_for_status()

        path.write_bytes(response.content)

        return path

    except Exception as error:

        print("Bild konnte nicht geladen werden:", error)

        return None


def create_missing_pdf(rows, set_name, filename):

    page_width = 827
    page_height = 1169
    row_bottom = 1105

    windows_fonts = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    font_paths = (
        windows_fonts / "arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    )
    bold_font_paths = (
        windows_fonts / "arialbd.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    )

    def load_font(size, bold=False):
        candidates = bold_font_paths if bold else font_paths

        for font_path in candidates:
            if font_path.exists():
                return ImageFont.truetype(str(font_path), size)

        return ImageFont.load_default()

    title_font = load_font(30, bold=True)
    name_font = load_font(21, bold=True)
    detail_font = load_font(16)
    quantity_font = load_font(20, bold=True)
    placeholder_font = load_font(14)

    def create_page():
        page = Image.new("RGB", (page_width, page_height), "white")
        draw = ImageDraw.Draw(page)
        draw.text((45, 35), "Fehlende Teile", font=title_font, fill="#222222")
        draw.text((45, 78), set_name, font=detail_font, fill="#555555")
        count_text = f"{len(rows)} Positionen"
        count_width = draw.textbbox((0, 0), count_text, font=detail_font)[2]
        draw.text(
            (page_width - 45 - count_width, 78),
            count_text,
            font=detail_font,
            fill="#555555"
        )
        draw.line((45, 108, page_width - 45, 108), fill="#cccccc", width=2)
        return page, draw

    def wrap_name(draw, text, max_width):
        words = str(text).split()
        lines = []
        line = ""

        for word in words or [""]:
            candidate = f"{line} {word}".strip()
            if line and draw.textbbox((0, 0), candidate, font=name_font)[2] > max_width:
                lines.append(line)
                line = word
            else:
                line = candidate

        if line:
            lines.append(line)

        return lines

    pages = []
    page, draw = create_page()
    cursor_y = 125

    for row in rows:
        name_lines = wrap_name(draw, row["name"], 470)
        row_height = max(125, 55 + len(name_lines) * 26 + 35)

        if cursor_y + row_height > row_bottom and cursor_y > 125:
            pages.append(page)
            page, draw = create_page()
            cursor_y = 125

        image_box = Image.new("RGB", (96, 96), "#f1f1f1")
        image_path = row.get("image_path")
        image_label = "Kein Bild"

        if image_path:
            try:
                with Image.open(image_path) as part_image:
                    part_image = part_image.convert("RGB")
                    part_image.thumbnail((90, 90))
                    image_box.paste(
                        part_image,
                        (
                            (96 - part_image.width) // 2,
                            (96 - part_image.height) // 2
                        )
                    )
                image_label = ""
            except OSError:
                image_label = "Bild fehlt"

        if image_label:
            placeholder_draw = ImageDraw.Draw(image_box)
            placeholder_draw.text(
                (8, 40),
                image_label,
                font=placeholder_font,
                fill="#777777"
            )

        page.paste(image_box, (45, cursor_y + 10))
        text_x = 160
        text_y = cursor_y + 13

        for line in name_lines:
            draw.text((text_x, text_y), line, font=name_font, fill="#222222")
            text_y += 26

        draw.text(
            (text_x, text_y + 3),
            f"Nr. {row['part_num']}  |  Farbe: {row['color']}"
            + ("  |  Ersatzteil" if row["is_spare"] else ""),
            font=detail_font,
            fill="#555555"
        )

        quantity_box = (660, cursor_y + 37, 782, cursor_y + 81)
        draw.rounded_rectangle(quantity_box, radius=8, fill="#e8f2e8")
        draw.text(
            (671, cursor_y + 47),
            f"Anzahl: {row['quantity']}",
            font=quantity_font,
            fill="#245b24"
        )

        cursor_y += row_height
        draw.line(
            (45, cursor_y, page_width - 45, cursor_y),
            fill="#e5e5e5",
            width=1
        )
        cursor_y += 8

    if not rows:
        draw.text(
            (45, 145),
            "Keine fehlenden Teile für dieses Set.",
            font=detail_font,
            fill="#555555"
        )

    pages.append(page)

    for index, page in enumerate(pages, start=1):
        ImageDraw.Draw(page).text(
            (page_width - 100, page_height - 35),
            f"Seite {index}/{len(pages)}",
            font=placeholder_font,
            fill="#777777"
        )

    pages[0].save(
        filename,
        format="PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=100
    )


# ============================================================
# HAUPTPROGRAMM
# ============================================================

class LegoManager:

    def __init__(self, root):

        self.root = root

        self.root.title("LEGO Teilemanager")
        self.root.geometry("1250x800")
        self.root.minsize(950, 600)

        self.data: LegoDatabase | None = None
        self.current_set: dict[str, Any] | None = None
        self.search_results: list[dict[str, Any]] = []

        self.visible_parts: dict[str, dict[str, Any]] = {}

        self.photo = None
        self.image_request = 0

        self.filter_var = tk.StringVar()
        self.hide_spares = tk.BooleanVar(value=False)
        self.only_missing = tk.BooleanVar(value=False)

        self.setup_style()
        self.create_interface()

        self.load_database()

    # ========================================================
    # DESIGN
    # ========================================================

    def setup_style(self):

        style = ttk.Style()

        style.theme_use("clam")

        style.configure(
            "Treeview",
            rowheight=32,
            font=("Segoe UI", 9)
        )

        style.configure(
            "Treeview.Heading",
            font=("Segoe UI", 9, "bold")
        )

    # ========================================================
    # OBERFLÄCHE
    # ========================================================

    def create_interface(self):

        main = ttk.Frame(
            self.root,
            padding=15
        )

        main.pack(fill="both", expand=True)

        # Überschrift

        ttk.Label(
            main,
            text="LEGO TEILEMANAGER",
            font=("Segoe UI", 22, "bold")
        ).pack(anchor="w")

        self.status = ttk.Label(
            main,
            text="Lade CSV-Dateien ..."
        )

        self.status.pack(anchor="w", pady=5)

        # ----------------------------------------------------
        # SET SUCHE
        # ----------------------------------------------------

        search_frame = ttk.LabelFrame(
            main,
            text="LEGO-Set suchen",
            padding=10
        )

        search_frame.pack(fill="x", pady=10)

        self.search_entry = ttk.Entry(
            search_frame,
            width=35,
            font=("Segoe UI", 11)
        )

        self.search_entry.pack(
            side="left",
            padx=5
        )

        self.search_entry.bind(
            "<Return>",
            lambda event: self.search_set()
        )

        ttk.Button(
            search_frame,
            text="Suchen",
            command=self.search_set
        ).pack(side="left", padx=5)

        self.set_combo = ttk.Combobox(
            search_frame,
            state="readonly",
            width=70
        )

        self.set_combo.pack(
            side="right",
            padx=5
        )

        self.set_combo.bind(
            "<<ComboboxSelected>>",
            self.select_set
        )

        # ----------------------------------------------------
        # SET INFORMATIONEN
        # ----------------------------------------------------

        self.set_title = ttk.Label(
            main,
            text="Kein Set ausgewählt",
            font=("Segoe UI", 15, "bold")
        )

        self.set_title.pack(anchor="w", pady=5)

        self.set_info = ttk.Label(
            main,
            text=""
        )

        self.set_info.pack(anchor="w")

        # ----------------------------------------------------
        # FILTER
        # ----------------------------------------------------

        filter_frame = ttk.Frame(main)

        filter_frame.pack(fill="x", pady=10)

        ttk.Label(
            filter_frame,
            text="Filter:"
        ).pack(side="left")

        filter_entry = ttk.Entry(
            filter_frame,
            textvariable=self.filter_var
        )

        filter_entry.pack(
            side="left",
            fill="x",
            expand=True,
            padx=8
        )

        filter_entry.bind(
            "<KeyRelease>",
            lambda event: self.refresh_table()
        )

        ttk.Checkbutton(
            filter_frame,
            text="Nur fehlende Teile",
            variable=self.only_missing,
            command=self.refresh_table
        ).pack(side="left", padx=5)

        ttk.Checkbutton(
            filter_frame,
            text="Ersatzteile ausblenden",
            variable=self.hide_spares,
            command=self.refresh_table
        ).pack(side="left", padx=5)

        ttk.Button(
            filter_frame,
            text="Bestand bearbeiten",
            command=self.edit_selected
        ).pack(side="left", padx=5)

        ttk.Button(
            filter_frame,
            text="Fehlteile als PDF exportieren",
            command=self.export_missing
        ).pack(side="left", padx=5)

        # ----------------------------------------------------
        # TABELLE UND VORSCHAU
        # ----------------------------------------------------

        body = ttk.Panedwindow(
            main,
            orient="horizontal"
        )

        body.pack(
            fill="both",
            expand=True
        )

        table_frame = ttk.Frame(body)

        preview_frame = ttk.LabelFrame(
            body,
            text="Teilevorschau",
            padding=12
        )

        body.add(table_frame, weight=5)
        body.add(preview_frame, weight=2)

        columns = (
            "part_num",
            "name",
            "color",
            "quantity",
            "owned",
            "missing",
            "type"
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse"
        )

        headers = {
            "part_num": "Teilenummer",
            "name": "Teil",
            "color": "Farbe",
            "quantity": "Benötigt",
            "owned": "Vorhanden",
            "missing": "Fehlend",
            "type": "Art"
        }

        widths = {
            "part_num": 100,
            "name": 230,
            "color": 120,
            "quantity": 75,
            "owned": 85,
            "missing": 75,
            "type": 85
        }

        for column in columns:

            self.tree.heading(
                column,
                text=headers[column]
            )

            self.tree.column(
                column,
                width=widths[column],
                anchor="center"
            )

        scrollbar = ttk.Scrollbar(
            table_frame,
            orient="vertical",
            command=self.tree.yview
        )

        self.tree.configure(
            yscrollcommand=scrollbar.set
        )

        self.tree.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        self.tree.tag_configure(
            "missing",
            background="#ffe5e5"
        )

        self.tree.tag_configure(
            "complete",
            background="#e3f5e3"
        )

        self.tree.tag_configure(
            "spare",
            foreground="#777777"
        )

        self.tree.bind(
            "<<TreeviewSelect>>",
            self.select_part
        )

        self.tree.bind(
            "<Double-1>",
            self.double_click
        )

        # ----------------------------------------------------
        # BILDVORSCHAU
        # ----------------------------------------------------

        self.image_label = ttk.Label(
            preview_frame,
            text="Teil auswählen",
            anchor="center"
        )

        self.image_label.pack(
            fill="both",
            expand=True
        )

        self.part_name_label = ttk.Label(
            preview_frame,
            text="",
            font=("Segoe UI", 11, "bold"),
            wraplength=230
        )

        self.part_name_label.pack(
            fill="x",
            pady=5
        )

        self.part_info_label = ttk.Label(
            preview_frame,
            text="",
            wraplength=230,
            justify="left"
        )

        self.part_info_label.pack(
            fill="x"
        )

        self.image_status = ttk.Label(
            preview_frame,
            text="Bilder werden bei Bedarf geladen"
        )

        self.image_status.pack(
            fill="x",
            pady=5
        )

        # ----------------------------------------------------
        # STATUSLEISTE
        # ----------------------------------------------------

        self.summary = ttk.Label(
            main,
            text="Noch kein Set geladen"
        )

        self.summary.pack(
            anchor="w",
            pady=10
        )

    # ========================================================
    # DATENBANK LADEN
    # ========================================================

    def load_database(self):

        def worker():

            try:

                data = LegoDatabase()

                if not data.sets:
                    raise Exception(
                        "sets.csv konnte nicht geladen werden."
                    )

                if not data.inventories:
                    raise Exception(
                        "inventories.csv konnte nicht geladen werden."
                    )

                if not data.inventory_parts:
                    raise Exception(
                        "inventory_parts.csv konnte nicht geladen werden."
                    )

                error = None

            except Exception as e:

                data = None
                error = str(e)

            def finish():

                if error:

                    messagebox.showerror(
                        "CSV-Fehler",
                        error
                    )

                    self.status.config(
                        text="Fehler beim Laden der Daten"
                    )

                    return

                self.data = data

                assert data is not None
                self.status.config(
                    text=(
                        f"{len(data.sets):,} Sets geladen | "
                        f"{len(data.parts):,} Teile geladen"
                    )
                )

            self.root.after(0, finish)

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    # ========================================================
    # SET SUCHEN
    # ========================================================

    def search_set(self):

        data = self.data

        if not data:
            messagebox.showwarning(
                "Bitte warten",
                "Die CSV-Dateien werden noch geladen."
            )
            return

        query = self.search_entry.get().strip()

        if not query:
            return

        results = data.search_sets(query)

        self.search_results = results

        if not results:

            messagebox.showinfo(
                "Keine Treffer",
                "Kein passendes Set gefunden."
            )

            return

        labels = []

        for row in results:

            labels.append(
                f"{row['set_num']} - "
                f"{row['name']} "
                f"({row.get('year', '')})"
            )

        self.set_combo["values"] = labels

        self.set_combo.current(0)

        self.load_set(results[0])

    # ========================================================
    # SET AUSWÄHLEN
    # ========================================================

    def select_set(self, event=None):

        index = self.set_combo.current()

        if index < 0:
            return

        self.load_set(
            self.search_results[index]
        )

    def load_set(self, lego_set: dict[str, Any]):

        data = self.data

        if not data:
            messagebox.showwarning(
                "Bitte warten",
                "Die CSV-Dateien werden noch geladen."
            )
            return

        self.current_set = lego_set

        set_num = lego_set["set_num"]

        inventory, parts = data.get_set_parts(
            set_num
        )

        if not inventory:

            messagebox.showwarning(
                "Kein Inventar",
                "Für dieses Set wurde kein Inventar gefunden."
            )

            return

        self.current_parts = parts

        theme = data.themes_dict.get(
            lego_set.get("theme_id", ""),
            "Unbekannt"
        )

        self.set_title.config(
            text=f"{set_num} - {lego_set['name']}"
        )

        self.set_info.config(
            text=(
                f"Baujahr: {lego_set.get('year', '')} | "
                f"Thema: {theme} | "
                f"Inventarversion: {inventory.get('version', '')}"
            )
        )

        self.refresh_table()

    # ========================================================
    # TABELLE AKTUALISIEREN
    # ========================================================

    def refresh_table(self):

        self.tree.delete(
            *self.tree.get_children()
        )

        self.visible_parts.clear()

        if not self.current_set:
            return

        set_num = self.current_set["set_num"]

        query = self.filter_var.get().lower()
        only_missing = self.only_missing.get()

        total_needed = 0
        total_owned = 0
        total_missing = 0

        regular_count = 0
        spare_count = 0

        for index, part in enumerate(self.current_parts):

            spare = part["is_spare"]

            if spare and self.hide_spares.get():
                continue

            searchable = (
                part["part_num"] +
                part["name"] +
                part["color"] +
                part["category"]
            ).lower()

            if query and query not in searchable:
                continue

            owned = get_owned(
                set_num,
                part["part_num"],
                part["color_id"],
                spare
            )

            needed = part["quantity"]

            missing = max(
                0,
                needed - owned
            )

            if only_missing and missing == 0:
                continue

            total_needed += needed
            total_owned += min(needed, owned)
            total_missing += missing

            if spare:
                spare_count += 1
            else:
                regular_count += 1

            iid = str(index)

            self.visible_parts[iid] = part

            tag = (
                "spare" if spare else
                "complete" if missing == 0 else
                "missing"
            )

            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    part["part_num"],
                    part["name"],
                    part["color"],
                    needed,
                    owned,
                    missing,
                    "Ersatzteil" if spare else "Regulär"
                ),
                tags=(tag,)
            )

        self.summary.config(
            text=(
                f"Reguläre Positionen: {regular_count} | "
                f"Ersatzteile: {spare_count} | "
                f"Benötigt: {total_needed} | "
                f"Vorhanden: {total_owned} | "
                f"Fehlend: {total_missing}"
            )
        )

    # ========================================================
    # TEIL AUSWÄHLEN
    # ========================================================

    def get_selected_part(self):

        selection = self.tree.selection()

        if not selection:
            return None

        return self.visible_parts.get(
            selection[0]
        )

    def select_part(self, event=None):

        part = self.get_selected_part()

        if not part:
            return

        self.part_name_label.config(
            text=part["name"]
        )

        self.part_info_label.config(
            text=(
                f"Teilenummer: {part['part_num']}\n"
                f"Farbe: {part['color']}\n"
                f"Kategorie: {part['category']}\n"
                f"Benötigt: {part['quantity']}\n"
                f"Typ: {'Ersatzteil' if part['is_spare'] else 'Regulär'}"
            )
        )

        self.load_part_image(part)

    # ========================================================
    # BILDER LADEN
    # ========================================================

    def load_part_image(self, part):

        url = part["img_url"]

        self.image_request += 1
        request_id = self.image_request

        self.image_label.config(
            image="",
            text="Bild wird geladen ..."
        )

        self.photo = None

        if not url:

            self.image_label.config(
                text="Kein Bild verfügbar"
            )

            self.image_status.config(
                text="Keine Bildadresse vorhanden"
            )

            return

        self.image_status.config(
            text="Online / lokaler Cache"
        )

        def worker():

            path = download_image(url)

            def finish():

                if request_id != self.image_request:
                    return

                if not path or not path.exists():

                    self.image_label.config(
                        image="",
                        text="Bild nicht verfügbar"
                    )

                    return

                try:

                    with Image.open(path) as img:

                        img = img.convert("RGBA")
                        img.thumbnail((280, 280))

                        self.photo = ImageTk.PhotoImage(
                            img.copy()
                        )

                    self.image_label.config(
                        image=self.photo,
                        text=""
                    )

                    self.image_status.config(
                        text="Bild lokal gespeichert"
                    )

                except Exception:

                    self.image_label.config(
                        image="",
                        text="Bild konnte nicht angezeigt werden"
                    )

            self.root.after(0, finish)

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    # ========================================================
    # BESTAND BEARBEITEN
    # ========================================================

    def double_click(self, event):

        row = self.tree.identify_row(event.y)

        if row:

            part = self.visible_parts.get(row)

            if part:
                self.edit_quantity(part)

    def edit_selected(self):

        part = self.get_selected_part()

        if not part:

            messagebox.showinfo(
                "Hinweis",
                "Bitte zuerst ein Teil auswählen."
            )

            return

        self.edit_quantity(part)

    def edit_quantity(self, part: dict[str, Any]):

        lego_set = self.current_set

        if not lego_set:
            messagebox.showinfo(
                "Hinweis",
                "Bitte zuerst ein Set auswählen."
            )
            return

        set_num = lego_set["set_num"]

        old = get_owned(
            set_num,
            part["part_num"],
            part["color_id"],
            part["is_spare"]
        )

        dialog = tk.Toplevel(self.root)

        dialog.title("Bestand bearbeiten")
        dialog.geometry("350x260")
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(
            dialog,
            padding=15
        )

        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text=part["name"],
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")

        ttk.Label(
            frame,
            text=(
                f"{part['part_num']} | {part['color']}"
            )
        ).pack(anchor="w", pady=5)

        ttk.Label(
            frame,
            text=f"Benötigt: {part['quantity']}"
        ).pack(anchor="w")

        ttk.Label(
            frame,
            text="Vorhandene Menge:"
        ).pack(anchor="w", pady=(15, 3))

        amount = tk.StringVar(
            value=str(old)
        )

        entry = ttk.Entry(
            frame,
            textvariable=amount
        )

        entry.pack(anchor="w")
        entry.focus_set()
        entry.selection_range(0, tk.END)

        def save():

            try:

                quantity = int(amount.get())

                if quantity < 0:
                    raise ValueError

            except ValueError:

                messagebox.showerror(
                    "Fehler",
                    "Bitte eine gültige Zahl ab 0 eingeben.",
                    parent=dialog
                )

                return

            save_owned(
                set_num,
                part["part_num"],
                part["color_id"],
                part["is_spare"],
                quantity
            )

            dialog.destroy()

            self.refresh_table()

            self.status.config(
                text="Bestand gespeichert"
            )

        buttons = ttk.Frame(frame)

        buttons.pack(
            fill="x",
            pady=15
        )

        ttk.Button(
            buttons,
            text="Speichern",
            command=save
        ).pack(side="left")

        ttk.Button(
            buttons,
            text="Abbrechen",
            command=dialog.destroy
        ).pack(side="right")

        entry.bind(
            "<Return>",
            lambda event: save()
        )

    # ========================================================
    # FEHLTEILE EXPORTIEREN
    # ========================================================

    def export_missing(self):

        if not self.current_set:
            return

        set_num = self.current_set["set_num"]

        filename = (
            BASE_DIR / "Missing" / 
            f"fehlteile_{set_num.replace('/', '_')}.pdf"
        )

        rows = []

        for part in self.current_parts:

            if part["is_spare"] and self.hide_spares.get():
                continue

            owned = get_owned(
                set_num,
                part["part_num"],
                part["color_id"],
                part["is_spare"]
            )

            missing = max(
                0,
                part["quantity"] - owned
            )

            if missing:
                rows.append({
                    "part_num": part["part_num"],
                    "name": part["name"],
                    "color": part["color"],
                    "quantity": missing,
                    "is_spare": part["is_spare"],
                    "img_url": part["img_url"]
                })

        set_name = f"{set_num} - {self.current_set['name']}"

        def create_export():
            try:
                filename.parent.mkdir(exist_ok=True)

                for row in rows:
                    row["image_path"] = download_image(row["img_url"])

                create_missing_pdf(rows, set_name, filename)
            except Exception as error:
                self.root.after(
                    0,
                    lambda error=error: messagebox.showerror(
                        "Export fehlgeschlagen",
                        f"Das PDF konnte nicht erstellt werden:\n{error}"
                    )
                )
                return

            self.root.after(
                0,
                lambda: messagebox.showinfo(
                    "Export erfolgreich",
                    f"{len(rows)} Fehlteilpositionen als PDF exportiert:\n"
                    f"{filename}"
                )
            )

        threading.Thread(
            target=create_export,
            daemon=True
        ).start()


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    init_database()

    root = tk.Tk()

    app = LegoManager(root)

    root.mainloop()
