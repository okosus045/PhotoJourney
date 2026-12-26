mod input;
use image::{DynamicImage, GenericImageView};
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
    fs,
    io::Write,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};
pub const VERSION: &str = "0.2.0";
pub const MAX_FILES: usize = 2000;
pub const MAX_ENTRIES: usize = 20000;
#[derive(Clone, Debug)]
pub struct Fingerprint {
    pub dh: u64,
    pub ah: u64,
    pub color: [u8; 12],
    pub crop: u8,
    pub contrast: u8,
}
#[derive(Clone, Debug, Serialize)]
pub struct Photo {
    pub path: String,
    pub size: u64,
    pub sha256: String,
    pub width: u32,
    pub height: u32,
    pub format: String,
    pub camera: bool,
    pub capture_date: bool,
    #[serde(skip)]
    pub fingerprints: Vec<Fingerprint>,
}
#[derive(Clone, Debug, Serialize)]
pub struct Link {
    pub a: String,
    pub b: String,
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dhash_distance: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ahash_distance: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub color_distance: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub crop_a: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub crop_b: Option<u8>,
}
#[derive(Debug, Serialize)]
pub struct Group {
    pub suggested_keep: String,
    pub note: &'static str,
    pub photos: Vec<Photo>,
    pub links: Vec<Link>,
}
#[derive(Debug, Serialize)]
pub struct Error {
    pub path: String,
    pub reason: String,
}
#[derive(Debug, Serialize)]
pub struct Report {
    pub version: &'static str,
    pub threshold: u32,
    pub scanned: usize,
    pub skipped: Vec<Error>,
    pub groups: Vec<Group>,
    pub examined: usize,
    pub truncated: bool,
}
fn bits(i: impl IntoIterator<Item = bool>) -> u64 {
    i.into_iter().fold(0, |v, b| (v << 1) | u64::from(b))
}
pub fn fingerprint(im: &DynamicImage, crop: u8) -> Fingerprint {
    let (w, h) = im.dimensions();
    let dx = (w as f64 * crop as f64 / 100.).round() as u32;
    let dy = (h as f64 * crop as f64 / 100.).round() as u32;
    let im = im.crop_imm(dx, dy, (w - 2 * dx).max(1), (h - 2 * dy).max(1));
    let rgb = DynamicImage::ImageRgb8(im.to_rgb8());
    let f = image::imageops::FilterType::Lanczos3;
    let pix = rgb.resize_exact(9, 8, f).to_luma8().into_raw();
    let dh = bits(
        (0..8)
            .flat_map(|y| (0..8).map(move |x| y * 9 + x))
            .map(|k| pix[k] > pix[k + 1]),
    );
    let gray = rgb.resize_exact(8, 8, f).to_luma8().into_raw();
    let avg: f64 = gray.iter().map(|&x| x as f64).sum::<f64>() / 64.;
    let ah = bits(gray.iter().map(|&v| v as f64 > avg));
    let color = rgb
        .resize_exact(2, 2, f)
        .to_rgb8()
        .into_raw()
        .try_into()
        .unwrap();
    Fingerprint {
        dh,
        ah,
        color,
        crop,
        contrast: gray.iter().max().unwrap() - gray.iter().min().unwrap(),
    }
}
pub fn load_photo(path: &Path, root: &Path) -> Result<Photo, String> {
    let l = input::load(path, 512 * 1024 * 1024, 50_000_000, true, true)?;
    let (width, height) = l.dimensions;
    let im = l.image.unwrap().thumbnail(768, 768);
    let fingerprints = [0, 10, 20]
        .into_iter()
        .filter(|&c| c == 0 || im.width().min(im.height()) >= 16)
        .map(|c| fingerprint(&im, c))
        .collect();
    Ok(Photo {
        path: path
            .strip_prefix(root)
            .map_err(|_| "Outside selected folder")?
            .to_string_lossy()
            .into(),
        size: l.metadata.len(),
        sha256: l.sha,
        width,
        height,
        format: l.format,
        camera: l.tags.camera,
        capture_date: l.tags.any_date,
        fingerprints,
    })
}
pub fn thumbnail_scoped(root: &Path, path: &Path) -> Result<image::RgbImage, String> {
    if !input::safe_child(root, path) {
        return Err("Image no longer in selected directory".into());
    }
    thumbnail(path)
}
pub fn thumbnail(path: &Path) -> Result<image::RgbImage, String> {
    Ok(
        input::load(path, 512 * 1024 * 1024, 50_000_000, true, true)?
            .image
            .unwrap()
            .thumbnail(260, 200)
            .to_rgb8(),
    )
}
fn compare(a: &Fingerprint, b: &Fingerprint, t: u32) -> Option<(bool, u32, u32, u32)> {
    if a.crop != 0 && b.crop != 0 || a.contrast.min(b.contrast) < 12 {
        return None;
    }
    let dh = (a.dh ^ b.dh).count_ones();
    let ah = (a.ah ^ b.ah).count_ones();
    let color = a
        .color
        .iter()
        .zip(b.color)
        .map(|(&x, y)| u32::from(x.abs_diff(y)))
        .sum::<u32>();
    (dh <= t && ah <= t + 2 && color <= 300).then_some((a.crop != 0 || b.crop != 0, dh, ah, color))
}
fn root(p: &mut [usize], mut i: usize) -> usize {
    while p[i] != i {
        p[i] = p[p[i]];
        i = p[i];
    }
    i
}
fn cancelled(c: &AtomicBool) -> Result<(), String> {
    if c.load(Ordering::Relaxed) {
        Err("Scan cancelled".into())
    } else {
        Ok(())
    }
}
pub fn group(photos: Vec<Photo>, t: u32, c: &AtomicBool) -> Result<Vec<Group>, String> {
    if t > 12 {
        return Err("Threshold must be 0–12".into());
    }
    let mut parent: Vec<usize> = (0..photos.len()).collect();
    let mut seen = HashMap::<String, usize>::new();
    let mut unique = Vec::<usize>::new();
    let mut links = Vec::new();
    for (i, p) in photos.iter().enumerate() {
        cancelled(c)?;
        if let Some(&j) = seen.get(&p.sha256) {
            let ri = root(&mut parent, i);
            let rj = root(&mut parent, j);
            parent[ri] = rj;
            links.push((
                j,
                Link {
                    a: photos[j].path.clone(),
                    b: p.path.clone(),
                    kind: "byte-identical".into(),
                    dhash_distance: None,
                    ahash_distance: None,
                    color_distance: None,
                    crop_a: None,
                    crop_b: None,
                },
            ));
            continue;
        }
        seen.insert(p.sha256.clone(), i);
        for &j in &unique {
            cancelled(c)?;
            let mut best = None;
            for a in &photos[j].fingerprints {
                for b in &p.fingerprints {
                    if let Some((crop, dh, ah, col)) = compare(a, b, t) {
                        let score = (crop, dh + ah, col);
                        if best.as_ref().is_none_or(|(s, _, _, _, _)| score < *s) {
                            best = Some((score, dh, ah, a.crop, b.crop));
                        }
                    }
                }
            }
            if let Some(((crop, _, color), dh, ah, ca, cb)) = best {
                let ri = root(&mut parent, i);
                let rj = root(&mut parent, j);
                if ri != rj {
                    parent[ri] = rj;
                    links.push((
                        j,
                        Link {
                            a: photos[j].path.clone(),
                            b: p.path.clone(),
                            kind: if crop {
                                "center-crop-like"
                            } else {
                                "visually-similar"
                            }
                            .into(),
                            dhash_distance: Some(dh),
                            ahash_distance: Some(ah),
                            color_distance: Some((color as f64 / 12. * 100.).round() / 100.),
                            crop_a: Some(ca),
                            crop_b: Some(cb),
                        },
                    ));
                }
            }
        }
        unique.push(i);
    }
    let mut grouped: BTreeMap<usize, Vec<Photo>> = BTreeMap::new();
    for (i, p) in photos.into_iter().enumerate() {
        grouped.entry(root(&mut parent, i)).or_default().push(p);
    }
    let mut edges: BTreeMap<usize, Vec<Link>> = BTreeMap::new();
    for (j, l) in links {
        edges.entry(root(&mut parent, j)).or_default().push(l);
    }
    let mut out = Vec::new();
    for (k, mut p) in grouped {
        if p.len() < 2 {
            continue;
        }
        p.sort_by_key(|x| {
            std::cmp::Reverse((
                u64::from(x.width) * u64::from(x.height),
                x.camera,
                x.capture_date,
                matches!(x.format.as_str(), "PNG" | "TIFF"),
                x.size,
            ))
        });
        out.push(Group{suggested_keep:p[0].path.clone(),note:"Suggested keep is a quality heuristic, not verified ancestry; transitive links can differ.",photos:p,links:edges.remove(&k).unwrap_or_default()});
    }
    out.sort_by_key(|g| (std::cmp::Reverse(g.photos.len()), g.suggested_keep.clone()));
    Ok(out)
}
pub fn scan(folder: &Path, t: u32, c: &AtomicBool) -> Result<Report, String> {
    if t > 12 {
        return Err("Threshold must be 0–12".into());
    }
    let m = fs::symlink_metadata(folder).map_err(|_| "Choose real local folder")?;
    if !m.is_dir() || !input::real(&m) {
        return Err("Choose real local folder".into());
    }
    let mut todo = vec![folder.to_path_buf()];
    let (mut photos, mut skipped) = (Vec::new(), Vec::new());
    let (mut examined, mut attempted) = (0, 0);
    let mut truncated = false;
    'outer: while let Some(p) = todo.pop() {
        cancelled(c)?;
        if !fs::symlink_metadata(&p).is_ok_and(|m| m.is_dir() && input::real(&m)) {
            continue;
        }
        let mut entries = Vec::<PathBuf>::new();
        let rd = match fs::read_dir(&p) {
            Ok(r) => r,
            Err(_) => continue,
        };
        for e in rd {
            cancelled(c)?;
            if examined >= MAX_ENTRIES {
                truncated = true;
                break;
            }
            examined += 1;
            if let Ok(e) = e {
                entries.push(e.path());
            }
        }
        entries.sort();
        let mut dirs = Vec::new();
        for p in entries {
            cancelled(c)?;
            let Ok(m) = fs::symlink_metadata(&p) else {
                continue;
            };
            if !input::real(&m) {
                continue;
            }
            if m.is_dir() {
                dirs.push(p);
                continue;
            }
            if !m.is_file()
                || !matches!(
                    p.extension()
                        .and_then(|x| x.to_str())
                        .unwrap_or("")
                        .to_ascii_lowercase()
                        .as_str(),
                    "jpg" | "jpeg" | "png" | "webp" | "bmp" | "gif" | "tif" | "tiff" | "avif"
                )
            {
                continue;
            }
            if attempted >= MAX_FILES {
                truncated = true;
                break 'outer;
            }
            attempted += 1;
            match if input::safe_child(folder, &p) {
                load_photo(&p, folder)
            } else {
                Err("Linked path".into())
            } {
                Ok(x) => photos.push(x),
                Err(reason) => skipped.push(Error {
                    path: p
                        .strip_prefix(folder)
                        .unwrap_or(&p)
                        .to_string_lossy()
                        .into(),
                    reason,
                }),
            }
        }
        todo.extend(dirs.into_iter().rev());
        if truncated {
            break;
        }
    }
    let scanned = photos.len();
    Ok(Report {
        version: VERSION,
        threshold: t,
        scanned,
        skipped,
        groups: group(photos, t, c)?,
        examined,
        truncated,
    })
}
pub fn export(p: &Path, r: &Report) -> Result<(), String> {
    let mut f = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(p)
        .map_err(|e| e.to_string())?;
    writeln!(
        f,
        "{}",
        serde_json::to_string_pretty(r).map_err(|e| e.to_string())?
    )
    .map_err(|e| e.to_string())
}
pub fn summary(r: &Report) -> String {
    let mut s = format!(
        "Scanned: {}; skipped: {}; groups: {}\n",
        r.scanned,
        r.skipped.len(),
        r.groups.len()
    );
    for (i, g) in r.groups.iter().enumerate() {
        s += &format!("{}. Suggested keep: {}\n", i + 1, g.suggested_keep);
        for p in &g.photos {
            s += &format!("   {} ({}x{}, {})\n", p.path, p.width, p.height, p.format);
        }
        s += &format!(
            "   {}\n",
            g.links
                .iter()
                .map(|l| l.kind.as_str())
                .collect::<BTreeSet<_>>()
                .into_iter()
                .collect::<Vec<_>>()
                .join(", ")
        );
    }
    if !r.groups.is_empty() {
        s += "Review visually; grouping and suggested keep are not proof of ancestry.\n";
    }
    if r.truncated {
        s += "Scan truncated at safety limit.\n";
    }
    s
}
