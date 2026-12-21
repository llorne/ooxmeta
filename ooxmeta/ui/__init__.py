from pathlib import Path


def run_gui(initial_files: list[Path] | None = None) -> None:
    from .window import launch_app

    launch_app(initial_files=initial_files)
