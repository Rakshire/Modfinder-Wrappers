> **AI disclosure:** substantial portions of this project's initial
> implementation, tests, documentation, and validation workflow were created by
> Devin, Cognition's AI software-engineering agent, under human direction.

# Modfinder Wrappers

`owlcat-modfinder-linux` is an unofficial Linux/Proton installer and launcher
for the Windows **ModFinder** mod managers used by Owlcat games.

Currently supported games:

- Pathfinder: Wrath of the Righteous (`wrath-of-the-righteous`, Steam app `1184370`)
- Warhammer 40,000: Rogue Trader (`rogue-trader`, Steam app `2186680`)

The project solves the Linux-specific integration problems that are outside
upstream ModFinder's scope:

- finds the Steam library containing the game instead of assuming `~/.steam`
- uses the same Proton installation and Proton prefix as the game
- bootstraps a private, shared Windows .NET Desktop Runtime, verified against
  Microsoft's published checksums
- pre-populates ModFinder's auto-detected game path
- keeps Wine's Steam-library drive letter pointed at the correct library
- works around the Wine multi-monitor XDnD signed-coordinate bug without
  modifying Proton
- audits mod directory names against canonical mod IDs, including case-only
  mismatches that can produce duplicate installs on Linux

> [!WARNING]
> This is an unofficial community wrapper, not affiliated with Owlcat,
> ModFinder, Nexus Mods, Valve, or Microsoft.  Back up saves and mod folders
> before using automated mod-management tools.

## Requirements

- x86_64 Linux with Python **3.11 or newer**
- Steam for Linux with the relevant game installed through Proton
- the game launched at least once, so its Proton prefix exists
- for Wrath of the Righteous: Unity Mod Manager already installed in the game
- Rogue Trader normally initializes its bundled Unity Mod Manager data when
  the game is first launched
- optional: `bubblewrap` (`bwrap`) for the drag-and-drop workaround overlay
- network access for the initial ModFinder and .NET downloads

No Python package dependencies are required; the implementation uses only the
standard library.

## Platform support

The project has been developed and validated on a Fedora-based x86_64
distribution with native Steam, using Valve's Proton 9, 10, and Experimental
and GE-Proton 10 and 11.  It intentionally avoids distribution-specific package manager
operations and system APIs: discovery uses ordinary Steam configuration files
and XDG directories, ModFinder and .NET are unpacked from upstream zip archives,
and the game runtime is the Proton/Wine build already managed by Steam.

It should therefore be largely distribution-agnostic across x86_64 Linux
installations that satisfy the requirements above.  Other distributions have
not been tested yet, so treat that as expected portability rather than a
support guarantee.  Two parts depend more on the system:

- ModFinder is started with Proton's Wine directly on the host, outside the
  Steam Linux Runtime container, so Wine needs the host's usual graphics and
  font libraries.  Distributions with unusual library layouts, such as NixOS,
  may need extra setup.
- The optional drag-and-drop overlay needs a working `bubblewrap` and a
  recognized Proton `win32u.so` binary.  Current Valve and GE builds of Proton
  10 and 11 are recognized; Proton 9 and older do not need the fix.  Ubuntu
  24.04 and later may block `bubblewrap` by default.  Without the overlay ModFinder still
  starts, but drag-and-drop can fail on some multi-monitor layouts.

Flatpak and Snap Steam directories are searched, but launching from those
installations has not been tested.

## Quick start

```bash
git clone https://github.com/Rakshire/Modfinder-Wrappers.git
cd Modfinder-Wrappers

./modfinder-linux list
./modfinder-linux doctor rogue-trader
./modfinder-linux install rogue-trader
./modfinder-linux run rogue-trader
```

For Wrath:

```bash
./modfinder-linux doctor wrath-of-the-righteous
./modfinder-linux install wrath-of-the-righteous
./modfinder-linux run wrath-of-the-righteous
```

If you prefer a `modfinder-linux` command outside the checkout, install it with
[pipx](https://pipx.pypa.io/).  Many distributions block plain
`pip install --user`.

```bash
pipx install .
modfinder-linux list
```

The source-checkout executable is the primary tested path.  If more than one
Steam installation exists, the one containing the selected game is used.

`install` creates an application-menu entry unless `--no-desktop` is passed.
Short aliases `rt`, `wrath`, and `wotr` are accepted anywhere a game ID is expected.
The entry executes the repository checkout in place, so rerun `install` if you
move the checkout.

## Commands

```text
modfinder-linux list
modfinder-linux doctor GAME [--app-dir PATH] [--proton-dir PATH]
modfinder-linux install GAME [--force] [--no-desktop] [--app-dir PATH] [--proton-dir PATH]
modfinder-linux run GAME [--print-command] [--no-dnd-fix] [--app-dir PATH] [--proton-dir PATH] [-- ARGS...]
modfinder-linux audit-mods GAME [--fix --yes] [--proton-dir PATH]
```

Useful examples:

```bash
# Explain exactly what would be launched, without changing anything
./modfinder-linux run rogue-trader --print-command

# Update to the latest upstream ModFinder release, if there is a newer one
./modfinder-linux install rogue-trader

# Reinstall the latest release even if it is already installed
./modfinder-linux install rogue-trader --force

# Audit folder names without changing anything
./modfinder-linux audit-mods wrath-of-the-righteous

# Rename only safe folder/ID mismatches after reviewing the report
./modfinder-linux audit-mods wrath-of-the-righteous --fix --yes
```

## What `install` does

For the selected game, the installer:

1. Discovers Steam, all configured library folders, the game installation, the
   matching `compatdata/<appid>` prefix, and the Proton runtime.  Both Valve and
   custom Proton builds are supported.  The build chosen for the game in Steam
   is used first, then the build that last ran the game, then Steam's default.
2. Downloads the latest appropriate ModFinder release:
   - Wrath releases come from `Pathfinder-WOTR-Modding-Community/ModFinder`
   - Rogue Trader releases come from `CasDragon/ModFinder`
3. Installs ModFinder under:

   ```text
   ~/.local/share/owlcat-modfinder-linux/apps/<game>/releases/<tag>
   ```

   with a `current` symlink used for launching.  Older release directories are
   retained rather than silently deleted.  Upstream does not publish checksums
   for these downloads, so they rely on HTTPS and GitHub; the SHA-256 of the
   downloaded archive is recorded for reference.

   With `--app-dir` or an `[apps]` override, files are updated in that directory
   instead.  Anything overwritten is first copied to a sibling
   `<directory>.backup-<timestamp>` directory, and a non-empty directory that
   does not already contain ModFinder is refused.
4. Downloads the configured Windows .NET runtime and Windows Desktop runtime
   zip files from `builds.dotnet.microsoft.com`, verifies both against
   Microsoft's published SHA-512 checksum file, and installs one shared private
   runtime under:

   ```text
   ~/.local/share/owlcat-modfinder-linux/runtimes/
   ```

   The launcher exposes this runtime through Wine's `Z:` drive and sets
   `DOTNET_ROOT` only for ModFinder.  It does **not** install .NET into
   `C:\Program Files` or modify other applications in the game prefix.
5. Pre-populates ModFinder's auto-detected game path while preserving its
   existing settings, including a Nexus API key if one has already been saved.
6. Optionally writes a freedesktop application entry and icon.
7. Performs a non-destructive mod-directory audit.

### .NET version choice

Current ModFinder builds target .NET 8 but declare `rollForward: "Major"` in
`ModFinder.runtimeconfig.json`.  The wrapper therefore uses a supported .NET
**10.0.16** Windows Desktop Runtime rather than installing the now end-of-life
.NET 8 line for new users.  This combination has been validated with the real
WPF applications under Proton.  Existing legacy global .NET 8 installations are
still accepted as a fallback, but the shared private runtime takes precedence.

## Drag-and-drop and multi-monitor Wine bug

Wine's XDnD implementation historically unpacked 16-bit drag coordinates as
unsigned values.  If a monitor is left of or above the primary monitor, valid
negative coordinates become huge positive values, so WPF believes the cursor is
outside the ModFinder window and cancels the drop.

Wine upstream fixed this in commit `e45f9ad9` by sign-extending those
coordinates.  Proton 10 and 11 builds, both Valve's and GE's, can still contain
the older code.  Proton 9 and older handle these coordinates differently and are
not affected.

When an exact known vulnerable `win32u.so` byte sequence is detected, this
wrapper:

- creates a patched copy under `~/.cache/owlcat-modfinder-linux/wine-dnd/`
- verifies the exact byte replacement
- overlays only that file with `bwrap --ro-bind` while launching ModFinder
- leaves the real Proton installation untouched

If the Proton build is already fixed, not affected, or has an unrecognized
layout, no patch is applied.  `doctor` reports which case applies.  If it is
unrecognized and drops fail, try another Proton build or move ModFinder to the
primary monitor.  The patched copy is keyed by the original file's SHA-256 hash
and is regenerated when Proton changes.

Notes:

- `bwrap --dev-bind / /` is used to preserve the normal runtime environment;
  it is an overlay mechanism, **not** a security sandbox.
- ModFinder only accepts archives dropped onto its bottom **"Drag zips here to
  install"** strip.

## Mod-directory audit

ModFinder installs updates into a directory named after the canonical mod ID.
If an older manual install used a different directory name, both versions can
coexist and ModFinder may abort its scan with duplicate-key errors.  Linux adds
another edge case because the filesystem is case-sensitive even though Windows
paths are normally case-insensitive.

`audit-mods` scans:

- UMM `Info.json` files and compares directory names with `Id`
- Owlcat `OwlcatModificationManifest.json` files and compares directory names
  with `UniqueName`
- duplicate canonical IDs, including IDs differing only by case

The default mode is read-only.  `--fix` only performs simple renames when the
target does not already exist; duplicates are never merged automatically.
Review the report first, then repeat with `--yes` if the proposed renames are
correct.

## User configuration

Most users do not need a configuration file.  If discovery needs an override,
create:

```text
~/.config/owlcat-modfinder-linux/config.toml
```

Example:

```toml
[steam]
root = "/home/example/.local/share/Steam"

[proton]
rogue-trader = "/home/example/.local/share/Steam/compatibilitytools.d/Proton-GE Latest"

[apps]
# Use an existing manually managed ModFinder directory instead of the
# versioned installation managed by this project.
rogue-trader = "/home/example/Applications/ModfinderRT"
```

Environment overrides:

- `STEAM_ROOT` — Steam installation root
- `PROTON_DIR` — Proton runtime directory
- `MODFINDER_LINUX_CONFIG` — alternate config file path
- the usual `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, and `XDG_CACHE_HOME`

## Troubleshooting

Start with:

```bash
./modfinder-linux doctor rogue-trader
./modfinder-linux doctor wrath-of-the-righteous
```

Common issues:

- **Game or prefix not found**: install the game through Steam and launch it
  once through Proton.
- **Wrath UMM missing**: install Unity Mod Manager using your existing method,
  then launch the game once.
- **Rogue Trader UMM missing**: launch Rogue Trader once; its mod infrastructure
  is initialized by the game.
- **Proton tool not found**: launch the game once through Steam so its Proton
  build is recorded, pass `--proton-dir`, or configure `[proton]` in the user
  config.
- **`bubblewrap is installed but not permitted to run`**: the distribution
  blocks unprivileged user namespaces, which is common on Ubuntu 24.04 and
  later.  ModFinder still runs without the drag-and-drop fix.  To enable the
  fix, allow `bwrap` through an AppArmor profile as described in your
  distribution's documentation.
- **Drag-and-drop canceled**: install `bubblewrap`, confirm `doctor` recognizes
  the Wine runtime, and drop zips specifically on the bottom install strip.
- **Application entry is stale after moving the repo**: rerun `install` so the
  desktop entry is regenerated.
- **`dosdevices/s:` exists but is not a symlink**: this can happen when a
  Proton prefix is stored on NTFS or was copied through a filesystem/tool that
  flattened symlinks.  The wrapper refuses to replace it automatically; move
  the prefix to a Linux filesystem or repair that entry manually after backing
  it up.

ModFinder's own logs live inside the relevant Proton prefix, normally under:

```text
drive_c/users/steamuser/AppData/Local/Modfinder/Log.txt
drive_c/users/steamuser/AppData/Local/ModfinderRT/Log.txt
```

## Development

Run the standard-library test suite:

```bash
cd Modfinder-Wrappers
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Compile-check the Python source:

```bash
python3 -m compileall -q src tests
```

Useful validation commands on a real machine:

```bash
./modfinder-linux list
./modfinder-linux doctor rogue-trader
./modfinder-linux doctor wrath-of-the-righteous
./modfinder-linux run rogue-trader --print-command
./modfinder-linux run wrath-of-the-righteous --print-command
```

The integration tests used during development never install real mods.  Use a
synthetic disposable archive and remove both its mod directory and any entry it
creates in `Params.xml` afterward.

## Repository layout

```text
modfinder-linux             # source-tree executable
src/modfinder_linux/        # implementation
src/modfinder_linux/data/games/   # per-game TOML definitions
src/modfinder_linux/data/icons/   # application-menu icons
tests/                      # standard-library unittest suite
```

## License

Copyright (c) 2026 owlcat-modfinder-linux contributors.

The original wrapper code is licensed under the GNU Affero General Public License,
version 3 or later (`AGPL-3.0-or-later`); see [LICENSE](LICENSE).  This strong
copyleft license is intended to keep distributed and network-offered derivative
versions open source.

The bundled ModFinder icons remain governed by their upstream MIT license.  Their
attribution is documented in [NOTICE](NOTICE), with the upstream license
reproduced in `licenses/ModFinder-MIT.txt`.  This repository is an independent
wrapper and does not include upstream ModFinder source code.
