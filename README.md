# PhotoJourney

**Preview 0.1.0** — [Download the complete source tree (ZIP)](PhotoJourney-0.1.0-source.zip). Extract the archive before running the instructions below. The package includes tests and all nested files.


[Русский README](README.ru.md)

A small local application that groups related photographs and helps compare the best versions. **It never deletes, renames, modifies, or uploads your photos.** The desktop interface includes side-by-side previews and a suggested keep candidate; the command line exports a report for larger archives.

## Run

Python 3.10+ and Pillow are required. The graphical interface uses Tkinter (included with typical Windows Python installers; on some Linux distributions install the optional Tk package). No account, admin permissions or online service is needed to scan. Installing Pillow requires access to a package source or a local wheel.

```powershell
python -m pip install -r requirements.txt
python photojourney_gui.py
```

After installing requirements, on Windows you can also double-click `PhotoJourney.pyw` to launch without a terminal, if Python file associations are configured. On Linux/macOS, substitute `python3` if needed. Or install as a normal Python package with `python -m pip install .`, which exposes the `photojourney` and `photojourney-gui` entry points.

- Choose a folder, select **Scan photos**, then click a member of a family. The highlighted member is the heuristic recommendation and the second pane shows its preview.
- **Cancel** stops between file operations and during grouping; an image currently being decoded must finish first. Previous completed scan results remain available.
- **Save report** writes a new JSON file; it will never overwrite an existing file.

## Command line

```powershell
python photojourney.py "C:\Pictures" --json photo-report.json
python photojourney.py "C:\Pictures" --threshold 4
python photojourney.py --gui "C:\Pictures"
```

The report contains relative paths, SHA-256, dimensions, format, bytes, two boolean metadata indicators, similarity links and skipped-file reasons. It does not contain image pixels, GPS coordinates, camera names or raw timestamps. Relative names may still be sensitive: review reports before sharing.

## Matching and ranking

- Exact duplicates use streaming SHA-256 of valid image files.
- Visual candidates require agreement between 64-bit gradient and brightness hashes plus a 2×2 color-layout check; low-contrast images only participate in exact matches. A BK tree searches the gradient fingerprint efficiently without an intentional all-pairs pass (very dense sets can still be slow).
- A small centered crop (10% or 20% inset on each side) can match a full image. Some recompression and resize variations are detected, but arbitrary crops, rotation beyond EXIF orientation, screenshots with interface chrome, heavy edits and similar-looking unrelated images are **not reliably distinguished**.
- Families are connected components, so a group can contain a chain of similarity rather than every pair matching. The report provides a spanning set of reasons, not every possible edge.
- Suggested keep ranks larger decoded pixel count first, then camera/capture-date EXIF presence, lossless format and file size. Ties are deterministic. Upscaled copies may outrank genuine originals; metadata can be missing or fabricated. Exact copies with different names cannot be ordered by ancestry. This is not a quality metric or recovery of actual historical lineage.

Single-frame JPEG, PNG, GIF, WebP, BMP, TIFF and AVIF (where supported by the installed Pillow decoder). Animated/multipage, malformed, >512 MiB or >50-megapixel images are skipped. Directory symlinks/junctions and symlink/reparse files are deliberately skipped; the initial path should be a real directory. Permission-inaccessible paths may be omitted. Scan a trusted folder whose contents are not actively being modified; this is not a malicious-file sandbox. Keep Pillow up to date.

## Demo and tests

`examples/demo_photos` contains five **synthetic** images (one exact duplicate, one recompression/resize, one center crop, one unrelated). Regenerate with `python examples/generate_demo.py` in a disposable copy.

```sh
python photojourney.py examples/demo_photos
python -m unittest discover -s tests -v
```

Expected demo: 5 scanned, 1 photo family, 4 members. No network access is used by tests or scanning. Windows and live GUI are not independently validated by the headless test suite. Open-source MIT; Pillow has a separate license.

**Windows UI QA:** native Tk 9.0 window creation and hidden geometry checks passed after a layout adjustment (1254×575 → 921×575 natural requested size). Visible layout has not yet been inspected.
