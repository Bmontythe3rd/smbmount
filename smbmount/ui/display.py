"""Rich-based display helpers for SMBMount."""

from typing import List

from rich import box
from rich.align import Align
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .. import __version__
from ..core.fstab import FstabEntry
from ..core.mounter import is_mounted

# Colour palette used throughout the UI
C_PRIMARY   = "bright_cyan"
C_SUCCESS   = "bright_green"
C_ERROR     = "bright_red"
C_WARN      = "bright_yellow"
C_DIM       = "grey62"
C_HEADING   = "bold white"


class Display:
    def __init__(self, console: Console):
        self.console = console

    # ------------------------------------------------------------------ #
    # Banner                                                               #
    # ------------------------------------------------------------------ #

    def show_banner(self) -> None:
        logo = Text()
        logo.append("SMB", style="bold bright_cyan")
        logo.append("Mount", style="bold white")

        tagline = Text(
            "Simple SMB Share Manager for Linux",
            style="dim white",
        )

        content = Align.center(Text.assemble(logo, "\n", tagline))

        self.console.print()
        self.console.print(
            Panel(
                content,
                border_style="bright_blue",
                padding=(1, 6),
                subtitle=f"[dim]v{__version__}[/dim]",
            )
        )
        self.console.print()

    # ------------------------------------------------------------------ #
    # Share table                                                          #
    # ------------------------------------------------------------------ #

    def show_current_mounts(self, entries: List[FstabEntry]) -> None:
        if not entries:
            self.console.print(
                Panel(
                    Align.center(
                        Text("No SMB shares configured yet.", style=C_DIM)
                    ),
                    title=f"[{C_HEADING}]Configured Shares[/{C_HEADING}]",
                    border_style="blue",
                    padding=(0, 2),
                )
            )
            self.console.print()
            return

        table = Table(
            box=box.ROUNDED,
            border_style="blue",
            header_style=f"bold {C_PRIMARY}",
            title="Configured SMB Shares",
            title_style=C_HEADING,
            show_lines=False,
            pad_edge=True,
        )

        table.add_column("#",          style="dim",          width=3,  justify="right")
        table.add_column("Host",       style="bright_white", no_wrap=True)
        table.add_column("Share",      style="white")
        table.add_column("Mount Point",style="white")
        table.add_column("Status",     justify="center",     width=12)
        table.add_column("Read-Only",  justify="center",     width=10)

        for idx, entry in enumerate(entries, start=1):
            mounted    = is_mounted(entry.mount_point)
            status     = f"[{C_SUCCESS}]● Active[/{C_SUCCESS}]" if mounted else f"[{C_ERROR}]○ Inactive[/{C_ERROR}]"
            read_only  = "yes" if "ro" in entry.options.split(",") else "—"

            table.add_row(
                str(idx),
                entry.host,
                entry.share_name,
                entry.mount_point,
                status,
                read_only,
            )

        self.console.print(table)
        self.console.print()

    # ------------------------------------------------------------------ #
    # Inline messages                                                      #
    # ------------------------------------------------------------------ #

    def success(self, msg: str) -> None:
        self.console.print(f"[{C_SUCCESS}]✓[/{C_SUCCESS}]  {msg}")

    def error(self, msg: str) -> None:
        self.console.print(f"[{C_ERROR}]✗[/{C_ERROR}]  {msg}")

    def warning(self, msg: str) -> None:
        self.console.print(f"[{C_WARN}]⚠[/{C_WARN}]  {msg}")

    def info(self, msg: str) -> None:
        self.console.print(f"[{C_PRIMARY}]ℹ[/{C_PRIMARY}]  {msg}")

    # ------------------------------------------------------------------ #
    # Wizard helpers                                                       #
    # ------------------------------------------------------------------ #

    def step_header(self, step: int, total: int, title: str) -> None:
        self.console.print()
        self.console.print(
            f"[{C_DIM}]Step {step} of {total}[/{C_DIM}]  "
            f"[bold]{title}[/bold]"
        )
        self.console.rule(style="dim blue")

    def summary_panel(self, rows: List[tuple]) -> None:
        """Render a key-value summary panel before final confirmation."""
        lines = "\n".join(
            f"  [dim]{label}:[/dim]  [{C_PRIMARY}]{value}[/{C_PRIMARY}]"
            for label, value in rows
        )
        self.console.print()
        self.console.print(
            Panel(
                lines,
                title=f"[{C_HEADING}]Configuration Summary[/{C_HEADING}]",
                border_style="blue",
                padding=(0, 2),
            )
        )
        self.console.print()

    def section(self, title: str) -> None:
        self.console.print()
        self.console.rule(f"[bold]{title}[/bold]", style="blue")
        self.console.print()
