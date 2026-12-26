use photojourney::*;
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::AtomicBool,
};
fn demo() -> &'static Path {
    Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/examples/demo_photos"))
}
fn copy_demo() -> (tempfile::TempDir, PathBuf) {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("фото with spaces");
    std::fs::create_dir(&p).unwrap();
    for e in std::fs::read_dir(demo()).unwrap() {
        let e = e.unwrap();
        std::fs::copy(e.path(), p.join(e.file_name())).unwrap();
    }
    (d, p)
}
#[test]
fn synthetic_family() {
    let r = scan(demo(), 6, &AtomicBool::new(false)).unwrap();
    assert_eq!(r.scanned, 5);
    assert_eq!(r.groups.len(), 1);
    let g = &r.groups[0];
    assert_eq!(g.photos.len(), 4);
    assert_eq!(g.photos[0].width, 960);
    assert_eq!(
        g.links
            .iter()
            .map(|x| x.kind.as_str())
            .collect::<BTreeSet<_>>(),
        BTreeSet::from(["byte-identical", "visually-similar", "center-crop-like"])
    );
}
#[test]
fn flat_no_merge() {
    let (_d, p) = copy_demo();
    for (n, c) in [("flat-1.png", [240, 0, 0]), ("flat-2.png", [245, 1, 1])] {
        image::RgbImage::from_pixel(30, 30, image::Rgb(c))
            .save(p.join(n))
            .unwrap();
    }
    let r = scan(&p, 6, &AtomicBool::new(false)).unwrap();
    assert!(!r
        .groups
        .iter()
        .flat_map(|g| &g.photos)
        .any(|p| p.path.starts_with("flat")));
}
#[test]
fn invalid_and_animation() {
    use image::{codecs::gif::GifEncoder, Frame, RgbaImage};
    let (_d, p) = copy_demo();
    std::fs::write(p.join("bad.jpg"), "not image").unwrap();
    let mut e = GifEncoder::new(std::fs::File::create(p.join("animation.gif")).unwrap());
    e.encode_frame(Frame::new(RgbaImage::new(8, 8))).unwrap();
    e.encode_frame(Frame::new(RgbaImage::new(8, 8))).unwrap();
    drop(e);
    let r = scan(&p, 6, &AtomicBool::new(false)).unwrap();
    assert_eq!(r.scanned, 5);
    assert_eq!(r.skipped.len(), 2);
}
#[test]
fn cancel_threshold() {
    assert!(scan(demo(), 6, &AtomicBool::new(true)).is_err());
    assert!(scan(demo(), 13, &AtomicBool::new(false)).is_err());
}
#[cfg(unix)]
#[test]
fn links() {
    let (_d, p) = copy_demo();
    std::os::unix::fs::symlink(demo().join("unrelated.png"), p.join("link.png")).unwrap();
    std::os::unix::fs::symlink(demo(), p.join("linked_dir")).unwrap();
    assert_eq!(scan(&p, 6, &AtomicBool::new(false)).unwrap().scanned, 5);
}
#[test]
fn actual_cli_read_only_export() {
    let (d, p) = copy_demo();
    let before = std::fs::read(p.join("landscape-original.png")).unwrap();
    let out = d.path().join("report.json");
    let cli = || {
        Command::new(env!("CARGO_BIN_EXE_photojourney"))
            .arg(&p)
            .arg("--json")
            .arg(&out)
            .output()
            .unwrap()
    };
    let o = cli();
    assert!(o.status.success());
    let s = String::from_utf8(o.stdout).unwrap();
    assert!(s.contains("Scanned: 5"));
    assert!(s.contains("groups: 1"));
    let j = std::fs::read_to_string(&out).unwrap();
    assert!(!j.contains(&p.to_string_lossy().to_string()));
    assert!(!cli().status.success());
    assert_eq!(j, std::fs::read_to_string(&out).unwrap());
    assert_eq!(
        before,
        std::fs::read(p.join("landscape-original.png")).unwrap()
    );
}
#[test]
fn preview_thumbnail() {
    let i = thumbnail(&demo().join("landscape-original.png")).unwrap();
    assert!(i.width() <= 260 && i.height() <= 200);
}
#[test]
fn all_exact_duplicate_files_unchanged() {
    let (_d, p) = copy_demo();
    let before = std::fs::read(p.join("landscape-copy.png")).unwrap();
    let r = scan(&p, 0, &AtomicBool::new(false)).unwrap();
    assert!(r
        .groups
        .iter()
        .flat_map(|g| &g.links)
        .any(|l| l.kind == "byte-identical"));
    assert_eq!(before, std::fs::read(p.join("landscape-copy.png")).unwrap());
}
#[cfg(unix)]
#[test]
fn replaced_parent_link_preview() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("sub");
    std::os::unix::fs::symlink(demo(), &p).unwrap();
    assert!(thumbnail_scoped(d.path(), &p.join("landscape-original.png")).is_err());
}
