use clap::Parser;
use std::{path::PathBuf, sync::atomic::AtomicBool};
#[derive(Parser)]
#[command(version, about = "Local read-only photo family discovery")]
struct Cli {
    folder: Option<PathBuf>,
    #[arg(long,default_value_t=6,value_parser=clap::value_parser!(u32).range(0..=12))]
    threshold: u32,
    #[arg(long)]
    json: Option<PathBuf>,
    #[arg(long)]
    gui: bool,
}
fn run() -> Result<(), String> {
    let a = Cli::parse();
    if a.gui || a.folder.is_none() {
        return gui(a.folder);
    }
    let s = photojourney::scan(&a.folder.unwrap(), a.threshold, &AtomicBool::new(false))?;
    if let Some(p) = a.json {
        photojourney::export(&p, &s)?;
    }
    print!("{}", photojourney::summary(&s));
    for e in s.skipped {
        eprintln!("Skipped {}: {}", e.path, e.reason)
    }
    Ok(())
}
#[cfg(feature = "gui")]
mod native;
#[cfg(feature = "gui")]
fn gui(p: Option<PathBuf>) -> Result<(), String> {
    native::run(p)
}
#[cfg(not(feature = "gui"))]
fn gui(_: Option<PathBuf>) -> Result<(), String> {
    Err("GUI not compiled; specify folder".into())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(2)
    }
}
