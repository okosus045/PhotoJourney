# PhotoJourney

[Русский](README.ru.md)

Find byte-identical SHA-256 duplicates and candidate visual families with dual dHash/aHash, coarse color layout, and center-crop comparisons. Keep suggestion ranks resolution, camera/date metadata presence, lossless format and size. Similarity and keep suggestions are heuristics, not proof of ancestry. Relative filenames/hashes are in JSON; review before sharing.

JPEG, PNG, WebP, BMP, GIF, TIFF. Animated and multi-page files rejected; AVIF is reported unsupported (no decoder compiled). Up to 512 MiB/50 MP per file; bounded decoder allocation; 768px thumbnails for hashing. Pair comparison is bounded quadratic (2,000 files). Resampling/rounding may differ slightly from Python/Pillow. No deletion or renaming.

## Build and run

Stable Rust: `cargo build --release --locked`. Default native egui GUI opens with no arguments; choose folder, scan/cancel, select result for local thumbnail, export only to a new file. CLI-only: `cargo build --release --locked --no-default-features`.

```sh
cargo run --locked --no-default-features -- ./examples/demo_photos --threshold 6 --json new-report.json
```

No network, no upload, no changes to input photos. Local folder selection only; symlinks/reparse points skipped, scanner capped at 2,000 candidate files and 20,000 entries. Cancellation checked between files and comparisons; an active decoder may finish first. Synthetic examples only. Tests: `cargo test --locked --no-default-features`. MIT.

**Native 0.2.0 migration**: the prior Python 0.1.0 implementation remains available for rollback. The new build does not use Python at runtime. Windows runtime and visual GUI testing remain unverified.

[Native 0.2.0 source archive](PhotoJourney-0.2.0-native-source.zip)
