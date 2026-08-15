"""SMBMount — entry point and top-level navigation."""

import os
import signal
import sys

import questionary
from questionary import Choice
from rich.console import Console

from .core.fstab import AUTOMOUNT_OPTION, FstabManager
from .core.mounter import (
    SMBMounter,
    check_cifs_utils,
    install_hint,
    is_mounted,
    mount_by_fstab,
    test_connection,
    unmount_share,
)
from .ui import prompts
from .ui.display import Display

console = Console()
display = Display(console)


# ------------------------------------------------------------------ #
# Bootstrap checks                                                     #
# ------------------------------------------------------------------ #

def _require_root() -> None:
    if os.geteuid() != 0:
        console.print()
        console.print(
            "[bold red]Error:[/bold red] SMBMount must be run as root "
            "so it can modify /etc/fstab and mount filesystems.\n\n"
            "  Try: [bold cyan]sudo smbmount[/bold cyan]"
        )
        console.print()
        sys.exit(1)


def _require_cifs() -> None:
    if not check_cifs_utils():
        display.error(
            "[bold]cifs-utils[/bold] is not installed — it provides [cyan]mount.cifs[/cyan] "
            "which is required to mount SMB shares."
        )
        hint = install_hint()
        if hint:
            display.info(f"Install it with:\n\n    [bold cyan]{hint}[/bold cyan]")
        console.print()
        sys.exit(1)


def _handle_sigint(sig, frame):  # noqa: ANN001
    console.print("\n\n[dim]Interrupted. Goodbye![/dim]\n")
    sys.exit(0)


# ------------------------------------------------------------------ #
# Wizard: add a new share                                              #
# ------------------------------------------------------------------ #

def _wizard_add(mounter: SMBMounter) -> None:
    console.print()
    display.section("Add New SMB Share")

    # Step 1 — Server & share name
    display.step_header(1, 5, "Server & Share")
    host = prompts.ask_host()
    if not host:
        return
    host = host.strip()

    share = prompts.ask_share()
    if not share:
        return
    share = share.strip()

    # Step 2 — Mount point
    display.step_header(2, 5, "Mount Point")
    safe = share.replace(" ", "_").lower()
    mount_point = prompts.ask_mount_point(f"/mnt/{safe}")
    if not mount_point:
        return
    mount_point = mount_point.strip()

    # Step 3 — Credentials
    display.step_header(3, 5, "Credentials")
    display.info("Credentials are stored in [bold]/etc/samba/credentials/[/bold] (root-only, mode 600).")
    console.print()

    username = prompts.ask_username()
    if username is None:
        return
    username = username.strip()

    password = prompts.ask_password()
    if password is None:
        return

    domain = prompts.ask_domain()
    if domain is None:
        return
    domain = domain.strip()

    # Step 4 — Protocol & options
    display.step_header(4, 5, "Protocol & Options")
    smb_version = prompts.ask_smb_version()
    if smb_version is None:
        return

    options = prompts.ask_mount_options()
    if options is None:
        return

    # Step 5 — Review & confirm
    display.step_header(5, 5, "Review")
    display.summary_panel([
        ("Server",      host),
        ("Share",       share),
        ("Full path",   f"//{host}/{share}"),
        ("Mount point", mount_point),
        ("Username",    username or "(guest)"),
        ("Domain",      domain    or "(none)"),
        ("SMB version", smb_version or "Auto"),
        ("Read-only",   "yes" if options["read_only"] else "no"),
    ])

    if not prompts.confirm("Save this configuration?"):
        display.info("Cancelled.")
        return

    # Optional connection test
    if options["test"]:
        console.print()
        with console.status("[cyan]Testing connection…[/cyan]", spinner="dots"):
            ok, err = test_connection(
                host, share,
                username or "guest",
                password,
                domain,
                smb_version,
            )

        if ok:
            display.success("Connection test passed.")
        else:
            display.error(f"Connection test failed: {err}")
            if not prompts.confirm("Proceed anyway and save to /etc/fstab?", default=False):
                return

    # Write to fstab and mount
    console.print()
    with console.status("[cyan]Configuring share…[/cyan]", spinner="dots"):
        ok, msg = mounter.add_share(
            host=host,
            share=share,
            mount_point=mount_point,
            username=username or "guest",
            password=password,
            domain=domain,
            read_only=options["read_only"],
            smb_version=smb_version,
            mount_now=options["mount_now"],
        )

    if ok:
        display.success(msg)
        if options["mount_now"]:
            display.info(f"Share is accessible at [bold cyan]{mount_point}[/bold cyan]")
    else:
        display.error(msg)


# ------------------------------------------------------------------ #
# Wizard: toggle mount / unmount                                       #
# ------------------------------------------------------------------ #

def _wizard_toggle(fstab: FstabManager) -> None:
    entries = fstab.get_managed_entries()
    if not entries:
        display.warning("No SMB shares configured yet.")
        return

    choices = []
    for e in entries:
        active = is_mounted(e.mount_point)
        icon   = "[green]●[/green]" if active else "[red]○[/red]"
        action = "Unmount" if active else "Mount"
        choices.append(
            Choice(
                f"{icon} {e.host}/{e.share_name}  →  {e.mount_point}  [{action}]",
                value=(e.mount_point, active),
            )
        )
    choices.append(Choice("← Back", value=None))

    console.print()
    result = questionary.select(
        "Select a share to toggle:",
        choices=choices,
        style=prompts.QSTYLE,
    ).ask()

    if not result:
        return

    mount_point, currently_mounted = result

    if currently_mounted:
        with console.status(f"[cyan]Unmounting {mount_point}…[/cyan]", spinner="dots"):
            ok, err = unmount_share(mount_point)
        if ok:
            display.success(f"Unmounted {mount_point}")
        else:
            display.error(f"Failed to unmount: {err}")
    else:
        with console.status(f"[cyan]Mounting {mount_point}…[/cyan]", spinner="dots"):
            ok, err = mount_by_fstab(mount_point)
        if ok:
            display.success(f"Mounted {mount_point}")
        else:
            display.error(f"Failed to mount: {err}")


# ------------------------------------------------------------------ #
# Wizard: remove a share                                               #
# ------------------------------------------------------------------ #

def _wizard_remove(mounter: SMBMounter, fstab: FstabManager) -> None:
    entries = fstab.get_managed_entries()
    if not entries:
        display.warning("No SMB shares configured yet.")
        return

    console.print()
    mount_point = prompts.select_from_entries(
        "Select share to remove:",
        entries,
    )
    if not mount_point:
        return

    console.print()
    if not prompts.confirm(
        f"Remove [bold]{mount_point}[/bold]? "
        "This will unmount it and delete the /etc/fstab entry.",
        default=False,
    ):
        display.info("Cancelled.")
        return

    with console.status("[cyan]Removing share…[/cyan]", spinner="dots"):
        ok, msg = mounter.remove_share(mount_point)

    if ok:
        display.success(msg)
    else:
        display.error(msg)


# ------------------------------------------------------------------ #
# Legacy configuration repair                                         #
# ------------------------------------------------------------------ #

def _offer_boot_persistence_repair(mounter: SMBMounter) -> None:
    entries = mounter.fstab.get_managed_entries_missing_option(
        AUTOMOUNT_OPTION
    )
    if not entries:
        return

    count = len(entries)
    noun = "share" if count == 1 else "shares"
    display.warning(
        f"Found {count} managed {noun} that may not become available after reboot."
    )
    if not prompts.confirm(
        "Enable on-demand mounting after reboot? "
        "A backup of /etc/fstab will be created.",
        default=True,
    ):
        return

    with console.status("[cyan]Updating boot persistence…[/cyan]", spinner="dots"):
        ok, msg = mounter.repair_boot_persistence()

    if ok:
        display.success(msg)
    else:
        display.error(msg)
    console.print()


# ------------------------------------------------------------------ #
# Main loop                                                            #
# ------------------------------------------------------------------ #

def main() -> None:
    signal.signal(signal.SIGINT, _handle_sigint)

    _require_root()
    _require_cifs()

    display.show_banner()

    mounter = SMBMounter()
    fstab   = mounter.fstab

    _offer_boot_persistence_repair(mounter)

    while True:
        display.show_current_mounts(fstab.get_managed_entries())

        action = questionary.select(
            "What would you like to do?",
            choices=[
                Choice("  Add a new SMB share",      value="add"),
                Choice("  Mount / Unmount a share",   value="toggle"),
                Choice("  Remove an SMB share",       value="remove"),
                Choice("  Exit",                      value="exit"),
            ],
            style=prompts.QSTYLE,
        ).ask()

        if action is None or action == "exit":
            console.print()
            console.print("[dim]Goodbye![/dim]")
            console.print()
            break
        elif action == "add":
            _wizard_add(mounter)
        elif action == "toggle":
            _wizard_toggle(fstab)
        elif action == "remove":
            _wizard_remove(mounter, fstab)

        console.print()


if __name__ == "__main__":
    main()
