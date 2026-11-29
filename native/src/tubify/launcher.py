"""Keep background helpers free of Qt imports, including in packaged executables."""

import sys
from pathlib import Path


if __name__ == "__main__" and not __package__:
    package_dir = Path(__file__).resolve().parent
    # Direct script execution must not shadow stdlib modules such as queue.
    sys.path[:] = [entry for entry in sys.path if Path(entry).resolve() != package_dir]
    sys.path.insert(0, str(package_dir.parent))
    __package__ = "tubify"


FLAGS = {"provider": "--provider-worker", "player": "--player-worker"}
# The Linux package ships the yt-dlp pinned in uv.lock here, so streaming never waits on the distribution's copy.
LINUX_VENDOR = Path("/usr/lib/tubify/vendor")


def use_bundled_extractor(vendor=LINUX_VENDOR, package=Path(__file__).resolve().parent):
    """Put the packaged yt-dlp ahead of any system copy, only when this is the packaged Tubify."""
    # A checkout or virtual environment keeps its own locked yt-dlp.
    if not package.is_relative_to(vendor.parent.parent) or not vendor.is_dir():
        return
    path = str(vendor)
    if path not in sys.path:
        sys.path.insert(0, path)


def application_command():
    frozen = getattr(sys, "frozen", False) or hasattr(sys.modules.get("__main__"), "__compiled__")
    return [sys.executable] if frozen else [sys.executable, str(Path(__file__).resolve())]


def process_command(role):
    return [*application_command(), FLAGS[role]]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    use_bundled_extractor()
    from .system.macos import prepare_runtime
    from .system.windows import prepare_runtime as prepare_windows_runtime

    prepare_runtime()
    prepare_windows_runtime()
    if args == [FLAGS["provider"]]:
        from .worker import main as worker_main

        return worker_main()
    if args == [FLAGS["player"]]:
        from .compat import main as player_main

        return player_main(["play"])
    from .app import main as app_main

    return app_main(args)


def compat_main():
    args = sys.argv[1:]
    use_bundled_extractor()
    if args in ([FLAGS["provider"]], [FLAGS["player"]]):
        return main(args)
    from .compat import main as check_main

    return check_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
