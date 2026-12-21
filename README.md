# ooxmeta

Desktop and CLI tool for inspecting, editing, and stripping metadata in Office Open XML files (`.docx`, `.pptx`, `.xlsx`).

Operates directly on the ZIP/XML package (`docProps/core.xml`, `docProps/app.xml`, `word/settings.xml`) without requiring Microsoft Office. Updates target nodes in place so Office namespace declarations and `mc:Ignorable` attributes stay valid.

## Features

- **Real-time Preview & Diff**: inspects `Creator`, `LastModifiedBy`, `Created`, `Modified`, `TotalTime`, `Revisions`, `Application`, `Company`/`Manager`, document volume, and OS file timestamps. Shows live previews as settings change, before/after diffs after processing, and copies any field on click.
- **Edit**: updates author, optional title/company, last-printed clearing, timestamps (keep original dates, keep only original Created date, multi-scale 7d/30d/1y/5y interactive slider, or manual dates with built-in calendar picker), revisions, proportional or manual edit time, Word `rsid` entries, and `Application` tags.
- **Strip**: removes personal and organizational metadata fields, resets revisions to `1` and `TotalTime` to `0`, with optional date reset.
- **Presets**: built-in and custom saved profiles persisted in `%APPDATA%\ooxmeta\config.json` on Windows (`~/.config/ooxmeta/config.json` on Linux).
- **OS timestamp sync**: aligns Windows file creation and modification times with document metadata via Win32 `SetFileTime` (`os.utime` on POSIX).
- **Desktop UI (PySide6)**: native drag-and-drop queue, direct Reveal-in-Explorer on processed files, EN/RU toggle, collapsible activity log, and background batch processing.

## Installation

### Windows binary
Download `ooxmeta.exe` from the [Releases](../../releases) page.

### From source
Requires Python 3.10+.

```bash
git clone https://github.com/llorne/ooxmeta.git
cd ooxmeta
pip install -r requirements.txt
python main.py
```

## CLI usage

```bash
# Inspect metadata
python main.py --inspect report.docx slides.pptx

# Edit while preserving the original Created date
python main.py --cli --author "John Doe" --keep-created --out alongside report.docx

# Edit metadata without touching any dates
python main.py --cli --author "John Doe" --keep-dates --out alongside report.docx

# Strip metadata
python main.py --cli --strip --out-dir ./clean report.docx sheet.xlsx
```

## Building the Windows executable

```bat
build_exe.bat
```

Output is written to `dist/ooxmeta.exe`. Pushing a version tag (`v1.2.0`) also triggers `.github/workflows/release.yml` to build and attach the binary to a GitHub Release.

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT
