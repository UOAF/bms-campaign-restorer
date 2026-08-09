# BMS Campaign Restorer

A small Windows utility that replenishes selected Falcon BMS campaign resources
without saving the campaign through Mission Commander and resetting the ground
campaign posture to `Consolidating`.

The current release targets **Falcon BMS 4.38 campaign versions 109 and 110**.

## Download

Download `BMS-Campaign-Restorer.exe` from the repository's
[latest release](../../releases/latest). No Python installation is required.

## What it can restore

- **Human squadrons: aircraft, pilots, and stores** — enabled by default.
- **Enemy squadron stores only** — does not revive enemy aircraft or pilots.
- **Enemy SAM supply only** — sets hostile `Air Defense` and `SHORAD` battalion
  supply to 100.

Enemy teams are derived from the player coalition's hostile/at-war team stances
inside the campaign save; they are not hard-coded to a country.

## GUI usage

1. Close Falcon BMS and Mission Commander.
2. Run `BMS-Campaign-Restorer.exe`.
3. Browse to, or paste the path of, one or more `.cam` files.
4. Confirm the theater `Data` folder. For stock KTO it is normally
   `C:\Falcon BMS 4.38\Data`.
5. Select the restoration options and click **Apply selected restorations**.

You can also drag one or more `.cam` files onto the EXE icon in Windows. This
opens the GUI with those campaign files already listed.

## Command-line usage

Human-squadron restoration is the default:

```powershell
BMS-Campaign-Restorer.exe --cli --theater "C:\Falcon BMS 4.38\Data" "C:\path\save.cam"
```

Enable all three repairs:

```powershell
BMS-Campaign-Restorer.exe --cli --enemy-air --enemy-sam --theater "C:\Falcon BMS 4.38\Data" "C:\path\save.cam"
```

Restore enemy stores only:

```powershell
BMS-Campaign-Restorer.exe --cli --no-human --enemy-air --theater "C:\Falcon BMS 4.38\Data" "C:\path\save.cam"
```

Multiple campaign files can be supplied in one command. Add `--json` for a
machine-readable report. The process returns exit code 0 when every campaign
succeeds and 1 when any campaign fails.

Run `BMS-Campaign-Restorer.exe --cli --help` for the full parameter list.

## Safety model

The selected `.cam` is patched in place so its save prefix stays valid. Before
replacement, the tool writes two files beside it:

- a timestamped `.cam.backup-YYYYMMDD-HHMMSS` backup;
- a timestamped `.restorer-audit-YYYYMMDD-HHMMSS.json` report.

Only byte ranges for the selected squadron roster, pilot statuses, squadron
stores, and/or SAM supply fields are modified. The tool validates that:

- every non-target unit record is byte-identical;
- every non-UNI embedded campaign section is byte-identical;
- the decoded UNI payload has the same length and parses completely after the edit.

Team definitions, campaign posture, objectives, movement state, and campaign
clock sections are not rewritten.

Falcon BMS may display cached squadron strength on the campaign load list. Load
the campaign and make a normal in-game **Save As** to refresh that display.

To undo an edit, close BMS, move the edited `.cam` aside, and rename its backup
to the original `.cam` filename.

## Building from source

Python 3.12 and PyInstaller are used for the release build:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements-build.txt
.venv\Scripts\pyinstaller --clean --noconfirm BMS-Campaign-Restorer.spec
```

Runtime source code has no third-party Python dependencies. It contains a
purpose-built parser for the small subset of BMS 4.38 campaign structures this
utility needs; it does not include or depend on `pyopencam`.

## License

MIT. See [LICENSE](LICENSE).
