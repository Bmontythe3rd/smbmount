# SMBMount

A polished terminal application that makes mounting SMB/Windows network shares on Linux simple and safe.

```
 SMBMount
 Simple SMB Share Manager for Linux
```

## Why SMBMount?

Mapping a Windows network share (`\\server\Documents`) on Linux traditionally means:

1. Manually editing `/etc/fstab` — a system-critical file where a typo can prevent boot
2. Storing your username and password in plaintext inside `/etc/fstab` — a security risk
3. Running multiple `sudo mount` / `sudo umount` commands with long option strings
4. Losing the mount after a reboot if you got the fstab options wrong

**SMBMount handles all of this for you** through a guided, menu-driven terminal UI.

---

## Features

- **Interactive wizard** — step-by-step prompts for host, share, mount point, and credentials
- **Secure credential storage** — passwords are written to `/etc/samba/credentials/` (mode `600`, root-only) and referenced by path in fstab — never stored in plaintext inside fstab itself
- **Connection test** — optionally verifies the share is reachable and credentials are correct before saving anything
- **Private connection testing** — credentials are passed through a temporary mode-`600` file, never process arguments
- **Automatic fstab management** — adds `_netdev`, `nofail`, and `x-systemd.automount` so shares mount on first access after boot without blocking boot if the server is offline
- **Timestamped fstab backups** — a backup is created before every write so changes are always reversible
- **Mount / Unmount** — toggle any configured share on or off without touching fstab
- **Remove** — cleanly unmount, remove the fstab entry, and delete the credential file in one step
- **SMB version selection** — supports SMB 1.0 through 3.1.1; defaults to kernel auto-negotiation (best for modern servers)
- **UID/GID passthrough** — files appear owned by the user who ran `sudo smbmount`, not root

---

## Requirements

| Requirement | Notes |
|-------------|-------|
| Linux (any distribution) | Tested on Ubuntu, Fedora, Arch, openSUSE |
| Python ≥ 3.8 | Usually pre-installed |
| `cifs-utils` | Provides `mount.cifs`; installed automatically by `install.sh` |
| Root / sudo | Required to write fstab and mount filesystems |

---

## Installation

### One-line install (recommended)

```bash
git clone https://github.com/Bmontythe3rd/smbmount.git
cd smbmount
sudo bash install.sh
```

The install script will:

1. Check your Python version
2. Install `cifs-utils` via your package manager (apt, dnf, pacman, or zypper)
3. Install the `smbmount` Python package and its dependencies (`rich`, `questionary`)

### Manual install via pip

```bash
git clone https://github.com/Bmontythe3rd/smbmount.git
cd smbmount
sudo pip install .
```

---

## Usage

```bash
sudo smbmount
```

The application opens with a table of all currently configured shares and a menu:

```
  Add a new SMB share
  Mount / Unmount a share
  Remove an SMB share
  Exit
```

### Adding a share

The wizard walks you through five steps:

| Step | What it asks |
|------|-------------|
| 1 — Server & Share | Hostname or IP address, share name |
| 2 — Mount Point | Local directory (suggests `/mnt/<sharename>`) |
| 3 — Credentials | Username, **masked password**, optional domain |
| 4 — Protocol & Options | SMB version, read-only flag, test + mount-now flags |
| 5 — Review | Summary before any changes are made |

After confirmation, SMBMount:

- Creates the mount point directory if it doesn't exist
- Writes credentials to a collision-resistant file under `/etc/samba/credentials/` (mode `600`)
- Appends an fstab entry like:

  ```
  //192.168.1.10/Documents  /mnt/documents  cifs  credentials=/etc/samba/credentials/192.168.1.10_Documents-2484be6f1997445b,uid=1000,gid=1000,iocharset=utf8,_netdev,nofail,x-systemd.automount  0  0
  ```

- Mounts the share immediately (optional)

### fstab backup

Every time SMBMount modifies `/etc/fstab` a uniquely named backup is created at `/etc/fstab.backup.<YYYYMMDD_HHMMSS_microseconds>`. Writes use atomic replacement so an interrupted update cannot leave a partially written file. To restore:

```bash
sudo cp /etc/fstab.backup.20260101_120000_000000 /etc/fstab
sudo mount -a
```

---

## Security

| Concern | How SMBMount addresses it |
|---------|--------------------------|
| Password exposure in fstab | Passwords are **never** written to fstab; only a path to the credential file is stored |
| Password exposure in process lists | Connection tests use a temporary mode-`600` credential file instead of command-line passwords |
| Credential file permissions | `/etc/samba/credentials/` is `700` (root only); each file is `600` |
| Password echoing in terminal | `questionary.password()` masks input — nothing appears on screen |
| fstab corruption | A timestamped backup is created before every write |
| Legacy SMB 1.0 | Selectable but clearly labelled as insecure; auto-negotiate is the default |

---

## Uninstalling a share

Use the **Remove** option inside SMBMount — it unmounts the share, removes the fstab entry, and deletes the credential file. SMBMount only lists and removes entries backed by its own credential directory; administrator-managed CIFS entries are left untouched.

To fully uninstall the application:

```bash
sudo pip uninstall smbmount
```

---

## Troubleshooting

### Connection test fails

- Check the server IP/hostname with `ping <host>`
- Verify the share name is correct (Windows is case-insensitive, Linux is not)
- Try specifying the SMB version explicitly (some older NAS devices require `vers=2.1` or `vers=1.0`)
- Ensure the firewall on the server allows SMB (TCP 445)

### Share mounts but files show as owned by root

SMBMount sets `uid` and `gid` from `SUDO_UID`/`SUDO_GID` automatically. If you installed via a script that runs as root (not via sudo from a normal user), pass the UID manually by editing the fstab entry: change `uid=0,gid=0` to your actual UID/GID (`id -u youruser`).

### Share does not mount on boot

SMBMount configures systemd to mount shares on first access after boot. The first access may take a moment while the connection is established. Existing configurations created by older SMBMount versions are detected at startup; accept the repair prompt to add `x-systemd.automount` after creating an fstab backup.

### "mount error(13): Permission denied"

Wrong username or password. Run `sudo smbmount`, select **Remove**, then **Add** the share again with the correct credentials.

---

## Project structure

```
smbmount/
├── smbmount/
│   ├── __init__.py
│   ├── main.py              # Entry point; main menu loop and wizards
│   ├── core/
│   │   ├── credentials.py   # Writes/reads /etc/samba/credentials/
│   │   ├── fstab.py         # Parses and modifies /etc/fstab
│   │   └── mounter.py       # mount.cifs calls, connection tests
│   └── ui/
│       ├── display.py       # Rich tables, panels, and status messages
│       └── prompts.py       # questionary-based interactive prompts
├── pyproject.toml
├── CHANGELOG.md
├── tests/
├── install.sh
├── LICENSE
└── README.md
```

---

## Contributing

Pull requests are welcome. Please open an issue first to discuss significant changes.

```bash
git clone https://github.com/Bmontythe3rd/smbmount.git
cd smbmount
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

---

## License

MIT — see [LICENSE](LICENSE).
