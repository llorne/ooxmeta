# ooxmeta

Desktop and CLI utility for inspecting, editing, and stripping metadata in Office Open XML files (`.docx`, `.pptx`, `.xlsx`).

Works directly on the underlying ZIP/XML structure (`docProps/core.xml`, `docProps/app.xml`, `word/settings.xml`) without requiring Microsoft Office. Patches target tags in place so Office namespace declarations and `mc:Ignorable` attributes stay intact.

## What it does

- **Inspect**: displays `Creator`, `LastModifiedBy`, `Created`, `Modified`, `TotalTime`, `Revisions`, `Application`, `Company`/`Manager`, document volume, and OS file timestamps.
- **Edit**: updates author fields, timestamps (random offset within an hour window or exact dates), revision counts, proportional or manual edit time, Word `rsid` entries, and `Application` tags.
- **Strip**: removes personal and organizational metadata fields, resets revision counter to `1` and `TotalTime` to `0`, with optional date reset.
- **OS timestamp sync**: aligns Windows file creation and modification times with document metadata via Win32 `SetFileTime` (`os.utime` on POSIX).
- **UI**: dark interface with EN/RU toggle, drag-and-drop file queue, input validation, and batch processing. Settings are stored in `%APPDATA%\ooxmeta\config.json` on Windows (`~/.config/ooxmeta/config.json` on Linux).

## Installation

### Prebuilt binary (Windows)
Download `ooxmeta.exe` from the [Releases](../../releases) page.

### From source
Requires Python 3.10+.

```bash
git clone https://github.com/llorne/ooxmeta.git
cd ooxmeta
pip install -r requirements.txt
python main.py
```

If `tkinterdnd2` is unavailable on your platform, the app starts normally with the standard file picker.

## CLI usage

```bash
# Inspect metadata
python main.py --inspect report.docx slides.pptx

# Edit using saved settings with overrides
python main.py --cli --author "John Doe" --out alongside report.docx

# Strip metadata
python main.py --cli --strip --out-dir ./clean report.docx sheet.xlsx
```

## Building the Windows executable

```bat
build_exe.bat
```

Output is written to `dist/ooxmeta.exe`. Pushing a version tag (`v1.1.0`) also triggers `.github/workflows/release.yml` to build and attach the binary to a GitHub Release.

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT
