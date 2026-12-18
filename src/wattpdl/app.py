"""WattPDL: Wattpad Story Downloader.

Public facade: imports all CLI flows from `flows/` and dispatches from `main()`.
"""
import os
import pathlib  # noqa: F401  (public facade for tests and extensions)
import sys
import time  # noqa: F401

from . import api, cli, cli_args, library, metacache, updater, writers  # noqa: F401
from . import config as config_mod
from . import progress as progress_mod  # noqa: F401
from .cli import console, step_rule  # noqa: F401
from .flows.batch import run_file_mode, run_search, run_update_library, run_user_mode
from .flows.common import (
    REPORT_ENTRIES,
    _ask_file_format,
    _ask_include_images,
    _fetch_story_tolerant,
    _output_base_name,
    _output_path,
    _search_table,
    _write_output,
    fetch_cover,
    fetch_story_or_exit,
    print_story_info,
    resolve_chapters,
    resolve_save_dir,
    should_skip_existing,
    warn_if_parts_missing,
    write_report,  # noqa: F401  (public facade)
)
from .flows.download import run_download
from .flows.library import run_author_info, run_check_updates, run_history, run_library, run_library_forget
from .flows.single import run_info, run_interactive, run_non_interactive, run_watch
from .flows.tooling import completion_script, doctor_checks, run_config_commands, run_doctor
from .i18n import t  # noqa: F401

__all__ = [
    "main", "api", "cli", "cli_args", "library", "metacache", "updater", "writers",
    "config_mod", "progress_mod", "console", "step_rule", "t", "pathlib", "time",
    "REPORT_ENTRIES", "write_report",
    "_ask_file_format", "_ask_include_images", "_fetch_story_tolerant",
    "_output_base_name", "_output_path", "_search_table", "_write_output",
    "fetch_cover", "fetch_story_or_exit", "print_story_info", "resolve_chapters",
    "resolve_save_dir", "should_skip_existing", "warn_if_parts_missing",
    "run_download", "run_non_interactive", "run_interactive", "run_info", "run_watch",
    "run_user_mode", "run_update_library", "run_search", "run_file_mode",
    "run_check_updates", "run_library", "run_library_forget", "run_author_info",
    "run_history", "completion_script", "doctor_checks", "run_config_commands", "run_doctor",
]


def _flush_stdout_quietly() -> None:
    """Exit cleanly when the reader of our output went away.

    Piping into `head` or a pager that quits early closes the pipe. The
    write then fails (BrokenPipeError on POSIX, OSError EINVAL on Windows)
    and the interpreter's shutdown flush prints an "Exception ignored"
    traceback and exits with code 120. Flushing here and pointing stdout at
    the null device on failure keeps the exit quiet and clean."""
    try:
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass


def main():
    cli.setup_console_encoding()
    try:
        _run_main()
    finally:
        _flush_stdout_quietly()


def _run_main():
    args = cli_args.parse_args()  # parse_args also sets the display language (i18n)
    cli.set_verbosity(quiet=args.quiet, verbose=args.verbose)
    REPORT_ENTRIES.clear()
    if args.proxy:
        api.set_proxy(args.proxy)

    # Validate before every early-return flow too: previously --doctor,
    # --config-set, --history and friends skipped validation entirely, so an
    # invalid --config-set item crashed with a traceback and conflicting
    # flags (for example --doctor --id 1) were silently ignored.
    try:
        cli_args.validate_common_args(args)
    except ValueError as e:
        console.print(f"[danger]❌  {e}[/danger]")
        sys.exit(1)

    if args.completion:
        print(completion_script(args.completion))
        return
    if args.doctor:
        run_doctor()
        return
    if args.author_info:
        run_author_info(args)
        return
    if args.history:
        run_history(args)
        return
    if args.config or args.config_set:
        run_config_commands(args)
        return

    if args.ui_lang:
        # The explicit --ui-lang choice is remembered for the next session;
        # an unwritable config folder must not stop the command itself.
        try:
            config_mod.save_config(ui_lang=args.ui_lang)
        except OSError:
            pass

    if not args.no_update_check:
        try:
            latest = updater.check_for_update()
            if latest:
                console.print(
                    f"[muted]{t('update.available', latest=latest)}[/muted] "
                    "[accent]pip install --upgrade wattpdl[/accent]\n"
                )
        except Exception:
            pass  # the update check must never stop the main application

    if cli.VERBOSE:
        console.print(f"[muted]verbose: mode={args.mode or 'default'}, format={args.format or 'default'}, "
                      f"workers={args.workers}, retries={args.retries}, timeout={args.timeout}[/muted]")

    try:
        if args.library:
            run_library(args)
        elif args.library_forget:
            run_library_forget(args)
        elif args.check_updates:
            run_check_updates(args)
        elif args.update_library:
            run_update_library(args)
        elif args.file:
            run_file_mode(args)
        elif args.search:
            run_search(args)
        elif args.user:
            run_user_mode(args)
        elif args.id:
            if args.info:
                run_info(args)
            elif args.watch:
                run_watch(args)
            else:
                run_non_interactive(args)
        else:
            run_interactive(args)
    except KeyboardInterrupt:
        # Ctrl+C is a normal way to stop a long download: exit quietly
        # instead of printing a Python traceback. Chapters that already
        # finished are in the resume journal, so running again continues.
        console.print(f"\n[muted]{t('interrupt.stopped')}[/muted]")
        sys.exit(130)

    if args.report:
        # Always written when asked (even an empty list), so scripts can rely on the file.
        try:
            write_report(args.report)
        except OSError as e:
            # An unwritable report path (read-only folder, parent is a file,
            # disk full) must not end the run with a traceback.
            console.print(f"[danger]{t('report.failed', path=args.report, error=e)}[/danger]")
            sys.exit(1)
        console.print(f"[muted]{t('report.written', path=args.report)}[/muted]")


if __name__ == "__main__":
    main()
