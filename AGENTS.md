# Agent notes for owlcat-modfinder-linux

## Commands

- Run tests: `PYTHONPATH=src python3 -m unittest discover -s tests -v`
- Compile-check: `python3 -m compileall -q src tests`
- Real diagnostics: `./modfinder-linux doctor rogue-trader` and `./modfinder-linux doctor wrath-of-the-righteous`
- Print launch command without launching: `./modfinder-linux run rogue-trader --print-command`

## Operational cautions

- Never test mod installation with a user's real mod. Use a disposable synthetic archive and clean both its directory and any matching `Params.xml` entry.
- Do not modify Proton installations. The Wine drag-and-drop fix is a cached per-hash copy overlaid with bwrap only while ModFinder runs.
- Do not delete old ModFinder release directories automatically; `current` selects the active version.
- The shared .NET runtime lives under XDG data and is exposed through `Z:`; do not install it into `C:\Program Files` in game prefixes.
- Mod directory `--fix` operations must never merge duplicate mod IDs.
