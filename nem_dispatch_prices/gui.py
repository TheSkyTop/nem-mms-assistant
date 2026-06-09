from __future__ import annotations

import csv
import queue
import threading
import traceback
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk
import tkinter.ttk as ttk

from .aemo import download_dispatchprice_month, iter_months
from .cli import parse_csv_arg, parse_datetime_arg, query_prices
from .custom_tables import query_monthly_bid_stats
from .load import import_bid_file, import_file
from .processing_maps import table_config
from .qa import answer_question
from .schema import connect, init_db
from .time_filters import dispatch_date_setup
from .watchlist import seed_default_watchlist, watchlist_duids


class App(ttk.Frame):
    def __init__(self, parent: tk.Tk):
        super().__init__(parent, padding=14)
        self.parent = parent
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.parent.title("NEM MMS Assistant")
        self.parent.geometry("980x680")
        self._build_style()
        self._build_widgets()
        self._poll_events()

    def _build_style(self) -> None:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TButton", padding=(8, 4))
        style.configure("Header.TLabel", font=("", 13, "bold"))

    def _build_widgets(self) -> None:
        self.grid(row=0, column=0, sticky="nsew")
        self.parent.rowconfigure(0, weight=1)
        self.parent.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(3, weight=1)

        paths = ttk.LabelFrame(self, text="Paths", padding=10)
        paths.grid(row=0, column=0, columnspan=2, sticky="ew")
        paths.columnconfigure(1, weight=1)
        self.db_path = tk.StringVar(value="data/nem_prices.sqlite")
        self.cache_dir = tk.StringVar(value="data/cache")
        self.output_path = tk.StringVar(value="data/bid_monthly_stats.csv")
        self._path_row(paths, 0, "SQLite DB", self.db_path, self._select_db_save)
        self._path_row(paths, 1, "AEMO cache", self.cache_dir, self._select_cache_dir)
        self._path_row(paths, 2, "CSV output", self.output_path, self._select_output_file)

        controls = ttk.LabelFrame(self, text="Time Range", padding=10)
        controls.grid(row=1, column=0, sticky="nsew", pady=(10, 0), padx=(0, 10))
        controls.columnconfigure(1, weight=1)
        self.start_time = tk.StringVar(value="2024/01/01 00:05:00")
        self.end_time = tk.StringVar(value="2024/01/02 00:00:00")
        self.groups = tk.StringVar(value="battery,traditional")
        self.duids = tk.StringVar(value="")
        self.bidtype = tk.StringVar(value="ENERGY")
        self.region = tk.StringVar(value="NSW1")
        self.limit = tk.IntVar(value=200)
        self.question = tk.StringVar(value="latest 10 prices in NSW1")
        self.dispatch_padding = tk.BooleanVar(value=False)
        self.rebuild = tk.BooleanVar(value=False)
        self._entry_row(controls, 0, "Start", self.start_time)
        self._entry_row(controls, 1, "End", self.end_time)
        self._entry_row(controls, 2, "Groups", self.groups)
        self._entry_row(controls, 3, "DUIDs", self.duids)
        self._entry_row(controls, 4, "Bid type", self.bidtype)
        self._entry_row(controls, 5, "Region", self.region)
        ttk.Label(controls, text="Limit").grid(row=6, column=0, sticky="w", pady=3)
        ttk.Spinbox(controls, from_=1, to=100000, textvariable=self.limit, width=12).grid(row=6, column=1, sticky="w", pady=3)
        ttk.Checkbutton(controls, text="Dispatch-day padding", variable=self.dispatch_padding).grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(controls, text="Re-download cached files", variable=self.rebuild).grid(row=8, column=0, columnspan=2, sticky="w")
        ttk.Label(controls, text="Question").grid(row=9, column=0, sticky="w", pady=(10, 3))
        ttk.Entry(controls, textvariable=self.question, width=34).grid(row=9, column=1, sticky="ew", pady=(10, 3))

        actions = ttk.LabelFrame(self, text="Actions", padding=10)
        actions.grid(row=1, column=1, sticky="nsew", pady=(10, 0))
        actions.columnconfigure(0, weight=1)
        buttons = [
            ("Initialise DB", self.init_database),
            ("Seed Watchlist", self.seed_watchlist),
            ("Import Dispatch Prices", self.import_dispatch_prices),
            ("Import Bid Data", self.import_bid_data),
            ("Show Recent Prices", self.show_recent_prices),
            ("Ask Question", self.ask_question),
            ("Export Monthly Bid Stats", self.export_monthly_bid_stats),
        ]
        for row, (text, command) in enumerate(buttons):
            ttk.Button(actions, text=text, command=command).grid(row=row, column=0, sticky="ew", pady=3)

        self.status = tk.StringVar(value="Ready")
        ttk.Label(self, textvariable=self.status, style="Header.TLabel").grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 4))

        output_frame = ttk.Frame(self)
        output_frame.grid(row=3, column=0, columnspan=2, sticky="nsew")
        output_frame.rowconfigure(0, weight=1)
        output_frame.columnconfigure(0, weight=1)
        self.output = tk.Text(output_frame, height=18, wrap="none")
        self.output.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(output_frame, orient="vertical", command=self.output.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        self.output.configure(yscrollcommand=yscroll.set)

    def _path_row(self, parent, row: int, label: str, variable: tk.StringVar, command) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3, padx=(8, 6))
        ttk.Button(parent, text="Browse", command=command).grid(row=row, column=2, pady=3)

    def _entry_row(self, parent, row: int, label: str, variable: tk.Variable) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=variable, width=34).grid(row=row, column=1, sticky="ew", pady=3)

    def init_database(self) -> None:
        self._run_background("Initialising database", self._init_database)

    def seed_watchlist(self) -> None:
        self._run_background("Seeding watchlist", self._seed_watchlist)

    def import_dispatch_prices(self) -> None:
        self._run_background("Importing dispatch prices", self._import_dispatch_prices)

    def import_bid_data(self) -> None:
        self._run_background("Importing bid data", self._import_bid_data)

    def show_recent_prices(self) -> None:
        self._run_background("Querying recent prices", self._show_recent_prices)

    def ask_question(self) -> None:
        self._run_background("Answering question", self._ask_question)

    def export_monthly_bid_stats(self) -> None:
        self._run_background("Exporting monthly bid stats", self._export_monthly_bid_stats)

    def _init_database(self) -> str:
        db_path = self._db_path()
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
        return f"Initialised {db_path}"

    def _seed_watchlist(self) -> str:
        db_path = self._db_path()
        with closing(connect(str(db_path))) as conn:
            init_db(conn)
            rows = seed_default_watchlist(conn)
        return f"Seeded {rows} watchlist rows in {db_path}"

    def _import_dispatch_prices(self) -> str:
        start_time, end_time = self._time_range()
        search_start, search_end = dispatch_date_setup(start_time, end_time) if self.dispatch_padding.get() else (start_time, end_time)
        total = 0
        cache_dir = self._cache_dir()
        with closing(connect(str(self._db_path()))) as conn:
            init_db(conn)
            for year, month in iter_months(search_start, search_end):
                cache_path = download_dispatchprice_month(cache_dir, year, month, rebuild=self.rebuild.get())
                rows = import_file(conn, cache_path, start_time=start_time, end_time=end_time)
                total += rows
                self._emit("log", f"Imported {rows} DISPATCHPRICE rows from {cache_path}")
        return f"Imported {total} dispatch price rows"

    def _import_bid_data(self) -> str:
        start_time, end_time = self._time_range()
        groups = parse_csv_arg(self.groups.get())
        explicit_duids = {duid.upper() for duid in parse_csv_arg(self.duids.get())}
        total = 0
        cache_dir = self._cache_dir()
        with closing(connect(str(self._db_path()))) as conn:
            init_db(conn)
            duids = explicit_duids or watchlist_duids(conn, groups)
            if not duids:
                raise ValueError("No DUIDs selected. Seed the watchlist or enter comma-separated DUIDs.")
            for table_name in ("BIDDAYOFFER_D", "BIDPEROFFER_D"):
                config = table_config(table_name)
                search_start, search_end = config.setup(start_time, end_time) if config.setup else (start_time, end_time)
                for year_text, month_text, day_text, _ in config.date_gen(search_start, search_end):
                    for cache_path in config.downloader(cache_dir, table_name, int(year_text), month_text, day_text, self.rebuild.get()):
                        table_start = None if table_name == "BIDDAYOFFER_D" else start_time
                        table_end = None if table_name == "BIDDAYOFFER_D" else end_time
                        rows = import_bid_file(conn, table_name, cache_path, start_time=table_start, end_time=table_end, duids=duids)
                        total += rows
                        self._emit("log", f"Imported {rows} {table_name} rows from {cache_path}")
        return f"Imported {total} bid rows for {len(duids)} DUIDs"

    def _show_recent_prices(self) -> str:
        with closing(connect(str(self._db_path()))) as conn:
            rows = list(query_prices(conn, self.region.get().strip().upper() or None, self.limit.get()))
        if not rows:
            return "No dispatch price rows found"
        lines = ["settlementdate\tregionid\trrp\tprice_status\tintervention"]
        lines.extend("\t".join("" if value is None else str(value) for value in row) for row in rows)
        return "\n".join(lines)

    def _ask_question(self) -> str:
        with closing(connect(str(self._db_path()))) as conn:
            answer = answer_question(conn, self.question.get(), self.limit.get())
        return answer.format(max_rows=self.limit.get())

    def _export_monthly_bid_stats(self) -> str:
        start_time, end_time = self._time_range()
        output_path = Path(self.output_path.get())
        output_path.parent.mkdir(parents=True, exist_ok=True)
        groups = parse_csv_arg(self.groups.get())
        with closing(connect(str(self._db_path()))) as conn:
            rows = list(query_monthly_bid_stats(conn, start_time, end_time, groups, self.bidtype.get(), self.limit.get()))
        if not rows:
            return "No monthly bid stats rows found"
        with output_path.open("w", newline="", encoding="utf-8") as raw:
            writer = csv.writer(raw)
            writer.writerow(rows[0].keys())
            writer.writerows([tuple(row) for row in rows])
        return f"Exported {len(rows)} monthly bid stats rows to {output_path}"

    def _db_path(self) -> Path:
        path = Path(self.db_path.get())
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _cache_dir(self) -> Path:
        path = Path(self.cache_dir.get())
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _time_range(self) -> tuple[datetime, datetime]:
        start_time = parse_datetime_arg(self.start_time.get())
        end_time = parse_datetime_arg(self.end_time.get())
        if end_time < start_time:
            raise ValueError("End time must be greater than or equal to start time")
        return start_time, end_time

    def _select_db_save(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".sqlite", filetypes=[("SQLite", "*.sqlite *.db"), ("All files", "*.*")])
        if path:
            self.db_path.set(path)

    def _select_cache_dir(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.cache_dir.set(path)

    def _select_output_file(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv"), ("All files", "*.*")])
        if path:
            self.output_path.set(path)

    def _run_background(self, label: str, func) -> None:
        self.status.set(label)
        self._log(f"{label}...")
        thread = threading.Thread(target=self._worker, args=(func,), daemon=True)
        thread.start()

    def _worker(self, func) -> None:
        try:
            self._emit("done", func())
        except Exception:
            self._emit("error", traceback.format_exc())

    def _emit(self, kind: str, message: str) -> None:
        self.events.put((kind, message))

    def _poll_events(self) -> None:
        while True:
            try:
                kind, message = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "done":
                self.status.set("Ready")
                self._log(message)
                messagebox.showinfo("Finished", message.splitlines()[0])
            elif kind == "error":
                self.status.set("Error")
                self._log(message)
                messagebox.showerror("Error", "The action failed. Details are in the output panel.")
            else:
                self._log(message)
        self.after(100, self._poll_events)

    def _log(self, message: str) -> None:
        self.output.insert("end", message.rstrip() + "\n")
        self.output.see("end")


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
