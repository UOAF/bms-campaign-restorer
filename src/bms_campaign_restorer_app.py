#!/usr/bin/env python3
"""Small Windows GUI for safe Falcon BMS campaign replenishment."""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from bms_campaign_restorer_core import (
    CampaignRestoreError,
    RestoreOptions,
    infer_theater_folder,
    inspect_campaign_teams,
    is_theater_data_folder,
    restore_campaign,
)


APP_TITLE = "BMS Campaign Restorer"


class RestorerApp(tk.Tk):
    def __init__(self, initial_paths: list[str]) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("840x760")
        self.minsize(804, 723)

        self.human_var = tk.BooleanVar(value=True)
        self.enemy_air_var = tk.BooleanVar(value=False)
        self.enemy_sam_var = tk.BooleanVar(value=False)
        self.team_vars: dict[int, tk.BooleanVar] = {}
        self.team_names: dict[int, str] = {}
        self.theater_var = tk.StringVar(value=self._default_kto_folder())
        self.path_var = tk.StringVar()

        self._build_ui()
        for raw in initial_paths:
            self._add_path(Path(raw.strip('"')))

    @staticmethod
    def _default_kto_folder() -> str:
        for candidate in (
            Path(r"C:\Falcon BMS 4.38\Data"),
            Path(r"C:\Falcon BMS 4.38 (Internal)\Data"),
        ):
            if is_theater_data_folder(candidate):
                return str(candidate)
        return ""

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)

        ttk.Label(root, text=APP_TITLE, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(
            root,
            text="Repairs selected resources inside .cam files without opening Mission Commander.",
        ).pack(anchor="w", pady=(2, 14))

        add_row = ttk.Frame(root)
        add_row.pack(fill="x")
        ttk.Entry(add_row, textvariable=self.path_var).pack(side="left", fill="x", expand=True)
        ttk.Button(add_row, text="Add path", command=self._add_typed).pack(side="left", padx=(8, 0))
        ttk.Button(add_row, text="Browse…", command=self._browse_campaigns).pack(side="left", padx=(8, 0))

        list_frame = ttk.Frame(root)
        list_frame.pack(fill="both", expand=True, pady=(8, 12))
        self.path_list = tk.Listbox(list_frame, selectmode="extended", height=7)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.path_list.yview)
        self.path_list.configure(yscrollcommand=scroll.set)
        self.path_list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        ttk.Button(root, text="Remove selected", command=self._remove_selected).pack(anchor="e")

        theater_box = ttk.LabelFrame(root, text="Theater Data folder", padding=10)
        theater_box.pack(fill="x", pady=(10, 10))
        theater_row = ttk.Frame(theater_box)
        theater_row.pack(fill="x")
        ttk.Entry(theater_row, textvariable=self.theater_var).pack(side="left", fill="x", expand=True)
        ttk.Button(theater_row, text="Browse…", command=self._browse_theater).pack(side="left", padx=(8, 0))
        ttk.Label(
            theater_box,
            text="Automatically inferred for saves inside a theater Campaign folder; otherwise this fallback is used.",
        ).pack(anchor="w", pady=(5, 0))

        options = ttk.LabelFrame(root, text="Restoration options", padding=10)
        options.pack(fill="x")
        ttk.Checkbutton(
            options,
            text="Restore human squadrons: aircraft, pilots, and stores",
            variable=self.human_var,
        ).pack(anchor="w")
        ttk.Checkbutton(
            options,
            text="Restore enemy squadron stores only",
            variable=self.enemy_air_var,
        ).pack(anchor="w", pady=(5, 0))
        ttk.Checkbutton(
            options,
            text="Restore enemy SAM battery supply only",
            variable=self.enemy_sam_var,
        ).pack(anchor="w", pady=(5, 0))

        sides = ttk.LabelFrame(root, text="Campaign teams to restore / use as reference", padding=10)
        sides.pack(fill="x", pady=(10, 0))
        team_list = ttk.Frame(sides)
        team_list.pack(fill="x")
        self.team_canvas = tk.Canvas(team_list, height=88, highlightthickness=0)
        team_scroll = ttk.Scrollbar(team_list, orient="vertical", command=self.team_canvas.yview)
        self.team_checks = ttk.Frame(self.team_canvas)
        self.team_window = self.team_canvas.create_window(
            (0, 0), window=self.team_checks, anchor="nw"
        )
        self.team_canvas.configure(yscrollcommand=team_scroll.set)
        self.team_canvas.pack(side="left", fill="x", expand=True)
        team_scroll.pack(side="right", fill="y")
        self.team_checks.bind("<Configure>", self._update_team_scroll_region)
        self.team_canvas.bind("<Configure>", self._resize_team_window)
        ttk.Label(self.team_checks, text="Add a campaign file to load its teams.").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            sides,
            text=(
                "Each campaign team can be selected independently. Teams identified as "
                "BLUFOR are checked by default; enemy options target teams hostile to "
                "your exact selection."
            ),
            wraplength=690,
        ).pack(anchor="w", pady=(8, 0))

        ttk.Label(
            root,
            text=(
                "Each CAM is patched in place after a timestamped backup. Only selected unit fields are "
                "changed; campaign posture/team/objective data is verified untouched."
            ),
            wraplength=710,
        ).pack(anchor="w", pady=(12, 8))

        self.run_button = ttk.Button(root, text="Apply selected restorations", command=self._run)
        self.run_button.pack(fill="x", ipady=6)
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(root, textvariable=self.status_var).pack(anchor="w", pady=(8, 0))

    def _add_path(self, path: Path) -> None:
        if path.suffix.lower() != ".cam":
            return
        resolved = str(path.expanduser().resolve())
        if resolved not in self.path_list.get(0, "end"):
            self.path_list.insert("end", resolved)
        inferred = infer_theater_folder(Path(resolved))
        if inferred is not None:
            self.theater_var.set(str(inferred))
        if len(self.path_list.get(0, "end")) == 1:
            self._refresh_team_choices(Path(resolved))

    def _refresh_team_choices(self, path: Path) -> None:
        try:
            info = inspect_campaign_teams(path)
        except CampaignRestoreError as exc:
            self.status_var.set(f"Could not read campaign teams: {exc}")
            return
        for child in self.team_checks.winfo_children():
            child.destroy()
        self.team_vars.clear()
        self.team_names.clear()
        for column, row in enumerate(info["teams"]):
            team_id = int(row["team_id"])
            self.team_names[team_id] = str(row["name"])
            variable = tk.BooleanVar(value=bool(row["default_selected"]))
            self.team_vars[team_id] = variable
            label = f"Team {team_id}: {row['name']} — {row['affiliation']}"
            if row["default_selected"]:
                label += " (default)"
            ttk.Checkbutton(
                self.team_checks,
                text=label,
                variable=variable,
            ).grid(row=column // 2, column=column % 2, sticky="w", padx=(0, 18), pady=2)
        self._update_team_scroll_region()

    def _update_team_scroll_region(self, _event: object = None) -> None:
        self.team_canvas.configure(scrollregion=self.team_canvas.bbox("all"))

    def _resize_team_window(self, event: tk.Event) -> None:
        self.team_canvas.itemconfigure(self.team_window, width=event.width)

    def _add_typed(self) -> None:
        raw = self.path_var.get().strip().strip('"')
        if raw:
            self._add_path(Path(raw))
            self.path_var.set("")

    def _browse_campaigns(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select Falcon BMS campaign saves",
            filetypes=(("Falcon campaign", "*.cam"), ("All files", "*.*")),
        )
        for path in paths:
            self._add_path(Path(path))

    def _browse_theater(self) -> None:
        path = filedialog.askdirectory(title="Select theater Data folder")
        if path:
            self.theater_var.set(path)

    def _remove_selected(self) -> None:
        for index in reversed(self.path_list.curselection()):
            self.path_list.delete(index)
        remaining = self.path_list.get(0, "end")
        if remaining:
            self._refresh_team_choices(Path(remaining[0]))
        else:
            for child in self.team_checks.winfo_children():
                child.destroy()
            self.team_vars.clear()
            self.team_names.clear()
            ttk.Label(self.team_checks, text="Add a campaign file to load its teams.").grid(
                row=0, column=0, sticky="w"
            )
            self._update_team_scroll_region()

    def _run(self) -> None:
        paths = [Path(value) for value in self.path_list.get(0, "end")]
        if not paths:
            messagebox.showerror(APP_TITLE, "Add at least one .cam file.")
            return
        team_ids = tuple(team_id for team_id, selected in self.team_vars.items() if selected.get())
        options = RestoreOptions(
            human_squadrons=self.human_var.get(),
            enemy_squadron_stores=self.enemy_air_var.get(),
            enemy_sam_supply=self.enemy_sam_var.get(),
            team_ids=team_ids,
        )
        if not any((options.human_squadrons, options.enemy_squadron_stores, options.enemy_sam_supply)):
            messagebox.showerror(APP_TITLE, "Select at least one restoration option.")
            return
        if not team_ids:
            messagebox.showerror(APP_TITLE, "Select at least one campaign team.")
            return

        fallback = Path(self.theater_var.get().strip().strip('"')) if self.theater_var.get().strip() else None
        self.run_button.configure(state="disabled")
        self.update_idletasks()
        summaries = []
        try:
            for index, cam in enumerate(paths, start=1):
                self.status_var.set(f"Processing {index}/{len(paths)}: {cam.name}")
                self.update_idletasks()
                theater = infer_theater_folder(cam) or fallback
                if theater is None:
                    raise CampaignRestoreError(
                        f"Could not infer the theater for {cam}. Select its theater Data folder."
                    )
                summaries.append(restore_campaign(cam, theater, options, backup=True))
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            self.status_var.set("Failed; original CAM backup was retained where created.")
            return
        finally:
            self.run_button.configure(state="normal")

        human = sum(item["counts"]["human_squadrons"] for item in summaries)
        enemy_air = sum(item["counts"]["enemy_squadrons"] for item in summaries)
        sams = sum(item["counts"]["enemy_sam_battalions"] for item in summaries)
        self.status_var.set("Completed successfully")
        messagebox.showinfo(
            APP_TITLE,
            (
                f"Processed {len(summaries)} campaign(s).\n\n"
                f"Human squadrons targeted: {human}\n"
                f"Enemy squadrons targeted: {enemy_air}\n"
                f"Enemy SAM battalions targeted: {sams}\n\n"
                "Selected teams: "
                + ", ".join(f"{team_id}: {self.team_names[team_id]}" for team_id in team_ids)
                + "\n\n"
                "Timestamped CAM backups and JSON audit reports were created beside each save.\n\n"
                "BMS may show cached strength on the load list until the campaign is loaded and saved natively."
            ),
        )


def _run_cli(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="BMS-Campaign-Restorer.exe --cli",
        description=(
            "Patch Falcon BMS campaign CAM files in place after creating "
            "timestamped backups. Human squadron restoration is enabled by default."
        ),
    )
    parser.add_argument("--cli", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--theater",
        type=Path,
        help="Fallback theater Data folder when it cannot be inferred from the CAM path.",
    )
    human_group = parser.add_mutually_exclusive_group()
    human_group.add_argument(
        "--human",
        dest="human",
        action="store_true",
        default=True,
        help="Restore human squadron aircraft, pilots, and stores (default).",
    )
    human_group.add_argument(
        "--no-human",
        dest="human",
        action="store_false",
        help="Disable human squadron restoration.",
    )
    parser.add_argument(
        "--enemy-air",
        action="store_true",
        help="Restore hostile squadron stores without changing their aircraft or pilots.",
    )
    parser.add_argument(
        "--enemy-sam",
        action="store_true",
        help="Set hostile Air Defense/SHORAD battalion supply to 100.",
    )
    selection_group = parser.add_mutually_exclusive_group()
    selection_group.add_argument(
        "--side",
        choices=("blufor", "redfor", "both"),
        help=(
            "Coalition shortcut. Omit both --side and --teams to use BLUFOR."
        ),
    )
    selection_group.add_argument(
        "--teams",
        metavar="IDS",
        help="Exact comma-separated campaign team IDs, for example --teams 1,2,4.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print complete machine-readable JSON results instead of summaries.",
    )
    parser.add_argument("campaigns", nargs="+", type=Path, help="One or more .cam files.")
    args = parser.parse_args(arguments)
    if args.teams:
        try:
            team_ids = tuple(dict.fromkeys(int(value.strip()) for value in args.teams.split(",")))
        except ValueError:
            parser.error("--teams must be a comma-separated list of numeric team IDs")
    else:
        team_ids = None
    options = RestoreOptions(
        human_squadrons=args.human,
        enemy_squadron_stores=args.enemy_air,
        enemy_sam_supply=args.enemy_sam,
        team_ids=team_ids,
    )
    reports = []
    failures = 0
    for cam in args.campaigns:
        try:
            theater = infer_theater_folder(cam) or args.theater
            if theater is None:
                raise CampaignRestoreError(
                    f"Could not infer the theater for {cam}; supply --theater."
                )
            if args.side:
                team_info = inspect_campaign_teams(cam)
                side_ids = tuple(
                    int(row["team_id"])
                    for row in team_info["teams"]
                    if (
                        (args.side == "both" and row["affiliation"] in {"BLUFOR", "REDFOR"})
                        or str(row["affiliation"]).lower() == args.side
                    )
                )
                run_options = RestoreOptions(
                    human_squadrons=args.human,
                    enemy_squadron_stores=args.enemy_air,
                    enemy_sam_supply=args.enemy_sam,
                    team_ids=side_ids,
                )
            else:
                run_options = options
            report = restore_campaign(cam, theater, run_options, backup=True)
            reports.append(report)
            if not args.json:
                counts = report["counts"]
                modified = report["modified_counts"]
                print(f"OK: {report['campaign']}")
                print(f"  Backup: {report['backup']}")
                print(f"  Audit:  {report['audit']}")
                print(
                    "  Selected teams: "
                    + ", ".join(
                        f"{team_id}: {name}"
                        for team_id, name in zip(
                            report["selected_team_ids"], report["selected_team_names"]
                        )
                    )
                )
                print(
                    "  Targeted/modified: "
                    f"human {counts['human_squadrons']}/{modified['human_squadrons']}, "
                    f"enemy-air {counts['enemy_squadrons']}/{modified['enemy_squadrons']}, "
                    f"enemy-SAM {counts['enemy_sam_battalions']}/"
                    f"{modified['enemy_sam_battalions']}"
                )
        except Exception as exc:
            failures += 1
            print(f"ERROR: {cam}: {exc}", file=sys.stderr)
    if args.json:
        print(json.dumps({"reports": reports, "failure_count": failures}, indent=2))
    return 1 if failures else 0


def _detach_console_for_gui() -> None:
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:
            ctypes.windll.kernel32.FreeConsole()
        except Exception:
            pass


def main() -> int:
    if "--cli" in sys.argv[1:]:
        return _run_cli(sys.argv[1:])
    _detach_console_for_gui()
    RestorerApp(sys.argv[1:]).mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

