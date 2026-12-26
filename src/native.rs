use eframe::egui;
use photojourney::Report;
use std::{
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc::{self, Receiver},
        Arc,
    },
};
#[derive(Default)]
struct App {
    folder: Option<PathBuf>,
    threshold: u32,
    result: Option<Report>,
    job: Option<Receiver<Result<Report, String>>>,
    cancel: Arc<AtomicBool>,
    status: String,
    group: usize,
    preview: Option<egui::TextureHandle>,
}
impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if let Some(j) = &self.job {
            if let Ok(r) = j.try_recv() {
                match r {
                    Ok(s) => {
                        self.status = format!(
                            "{} photos • {} skipped • {} groups{}",
                            s.scanned,
                            s.skipped.len(),
                            s.groups.len(),
                            if s.truncated { " • truncated" } else { "" }
                        );
                        self.result = Some(s)
                    }
                    Err(e) => self.status = e,
                }
                self.job = None;
            }
        }
        egui::TopBottomPanel::top("top").show(ctx,|ui|{ui.heading("PhotoJourney");ui.label("Local photo families • Suggested keep is a quality heuristic, not verified ancestry");ui.separator();ui.horizontal(|ui|{if ui.add_enabled(self.job.is_none(),egui::Button::new("Choose folder…")).clicked(){if let Some(p)=rfd::FileDialog::new().pick_folder(){self.folder=Some(p);self.result=None;self.preview=None;}}ui.label(self.folder.as_ref().map(|p|p.display().to_string()).unwrap_or("No folder selected".into()));});ui.horizontal(|ui|{ui.add(egui::Slider::new(&mut self.threshold,0..=12).text("Similarity threshold"));if ui.add_enabled(self.folder.is_some()&&self.job.is_none(),egui::Button::new("Scan")).clicked(){let p=self.folder.clone().unwrap();let t=self.threshold;let c=Arc::new(AtomicBool::new(false));self.cancel=c.clone();let(tx,rx)=mpsc::channel();self.job=Some(rx);self.status="Scanning locally…".into();self.result=None;self.preview=None;self.group=0;let ctx=ctx.clone();std::thread::spawn(move||{let _=tx.send(photojourney::scan(&p,t,&c));ctx.request_repaint();});}if ui.add_enabled(self.job.is_some(),egui::Button::new("Cancel")).clicked(){self.cancel.store(true,Ordering::Relaxed);}if ui.add_enabled(self.result.is_some(),egui::Button::new("Export JSON…")).clicked(){if let Some(p)=rfd::FileDialog::new().add_filter("JSON",&["json"]).save_file(){self.status=photojourney::export(&p,self.result.as_ref().unwrap()).map(|_|"Saved new report".into()).unwrap_or_else(|e|e);}}});ui.label(&self.status);});
        egui::SidePanel::left("groups")
            .default_width(300.)
            .show(ctx, |ui| {
                ui.heading("Candidate families");
                if let Some(s) = &self.result {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        for (i, g) in s.groups.iter().enumerate() {
                            if ui
                                .selectable_label(
                                    i == self.group,
                                    format!("{} • {} files", i + 1, g.photos.len()),
                                )
                                .clicked()
                            {
                                self.group = i;
                                self.preview = None;
                            }
                        }
                    });
                }
            });
        let mut chosen = None;
        egui::CentralPanel::default().show(ctx, |ui| {
            ui.heading("Review family");
            if let Some(t) = &self.preview {
                ui.image(t);
            }
            if let Some(g) = self.result.as_ref().and_then(|s| s.groups.get(self.group)) {
                ui.label(format!("Suggested keep: {}", g.suggested_keep));
                egui::ScrollArea::vertical().show(ui, |ui| {
                    for p in &g.photos {
                        if ui
                            .button(format!(
                                "{} • {}×{} {}",
                                p.path, p.width, p.height, p.format
                            ))
                            .clicked()
                        {
                            chosen = Some(p.path.clone());
                        }
                    }
                    ui.separator();
                    for l in &g.links {
                        ui.label(format!("{} ↔ {} • {}", l.a, l.b, l.kind));
                    }
                });
            }
            ui.label("Report includes relative filenames and SHA-256; review before sharing.");
        });
        if let (Some(p), Some(base)) = (chosen, &self.folder) {
            let p = base.join(p);
            match photojourney::thumbnail_scoped(base, &p) {
                Ok(im) => {
                    self.preview = Some(ctx.load_texture(
                        "photo",
                        egui::ColorImage::from_rgb(
                            [im.width() as usize, im.height() as usize],
                            im.as_raw(),
                        ),
                        Default::default(),
                    ))
                }
                Err(e) => self.status = e,
            }
        }
        if self.job.is_some() {
            ctx.request_repaint_after(std::time::Duration::from_millis(100));
        }
    }
}
pub fn run(folder: Option<PathBuf>) -> Result<(), String> {
    eframe::run_native(
        "PhotoJourney",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default()
                .with_inner_size([1080., 740.])
                .with_min_inner_size([760., 520.]),
            ..Default::default()
        },
        Box::new(|cc| {
            cc.egui_ctx.set_visuals(egui::Visuals::dark());
            Ok(Box::new(App {
                folder,
                threshold: 6,
                ..Default::default()
            }))
        }),
    )
    .map_err(|e| format!("GUI unavailable: {e}"))
}
