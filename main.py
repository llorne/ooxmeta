import argparse
from pathlib import Path
import sys

from ooxmeta import __app_name__, __version__
from ooxmeta.config import AppConfig
from ooxmeta.core import inspect_file, process_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=__app_name__,
        description="Inspect, edit, or strip OOXML metadata (.docx, .pptx, .xlsx).",
    )
    parser.add_argument("files", nargs="*", help="Input .docx, .pptx, or .xlsx files")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--cli", action="store_true", help="Run without GUI using saved settings and CLI flags")
    parser.add_argument("--inspect", action="store_true", help="Print file metadata and exit")
    parser.add_argument("--strip", action="store_true", help="Strip identifying metadata instead of editing")
    parser.add_argument("--author", type=str, help="Override author name")
    parser.add_argument("--title", type=str, help="Override document title")
    parser.add_argument("--company", type=str, help="Override company field")
    parser.add_argument("--out", choices=["desktop", "alongside", "custom", "overwrite"], help="Output mode")
    parser.add_argument("--out-dir", type=str, help="Output directory (implies --out custom)")
    parser.add_argument("--keep-dates", action="store_true", help="Keep both original Created and Modified dates")
    parser.add_argument("--keep-created", action="store_true", help="Keep original Created date while updating Modified")
    parser.add_argument("--no-fs-sync", action="store_true", help="Do not sync filesystem timestamps")
    return parser


def run_cli(args: argparse.Namespace) -> int:
    if not args.files:
        print("No input files specified.", file=sys.stderr)
        return 1

    if args.inspect:
        rc = 0
        for raw in args.files:
            p = Path(raw)
            try:
                m = inspect_file(p)
                print(f"=== {p.name} ===")
                print(f"  Creator:          {m.creator or '-'}")
                print(f"  LastModifiedBy:   {m.last_modified_by or '-'}")
                print(f"  Title:            {m.title or '-'}")
                print(f"  Company:          {m.company or '-'}")
                print(f"  Created:          {m.created or '-'}")
                print(f"  Modified:         {m.modified or '-'}")
                print(f"  LastPrinted:      {m.last_printed or '-'}")
                print(f"  TotalTime (min):  {m.total_time or '-'}")
                print(f"  Revisions:        {m.revision or '-'}")
                print(f"  Application:      {m.application or '-'}")
                print(f"  OS Timestamps:    {m.fs_created or '-'} | {m.fs_modified or '-'}")
            except Exception as e:
                print(f"[ERROR] {p}: {e}", file=sys.stderr)
                rc = 1
        return rc

    cfg = AppConfig.load()
    if args.strip:
        cfg.mode = "strip"
    if args.author is not None:
        cfg.author = args.author
    if args.title is not None:
        cfg.title = args.title
    if args.company is not None:
        cfg.company = args.company
    if args.out_dir:
        cfg.output_mode = "custom"
        cfg.custom_output_dir = args.out_dir
    elif args.out:
        cfg.output_mode = args.out
    if args.keep_dates:
        cfg.date_mode = "keep"
    if args.keep_created:
        cfg.keep_original_created = True
    if args.no_fs_sync:
        cfg.sync_fs_timestamps = False

    rc = 0
    for raw in args.files:
        p = Path(raw)
        try:
            res = process_file(p, cfg)
            print(f"[OK] {p.name} -> {res.output}")
        except Exception as e:
            print(f"[ERROR] {p}: {e}", file=sys.stderr)
            rc = 1
    return rc


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.cli or args.inspect:
        return run_cli(args)

    from ooxmeta.ui import run_gui

    initial = [Path(f) for f in args.files if Path(f).is_file()]
    run_gui(initial_files=initial)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
