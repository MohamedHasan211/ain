// ain_walk — الووكر السريع بتاع عين.
//
// بيمشي على نفس المسارات اللي `ain index` بيمشي عليها، وبيطلع نفس الشكل
// بالظبط، فالبايثون بيقرا النتيجة ويكتب الفهرس زي ما هو.
//
// قراءة بس: بيفتح الملفات عشان البصمة، وما بيكتب أي حاجة غير الـ stdout.
// البصمات بتيجي من كاش hashes.json اللي عين بيحتفظ بيه، فمفيش أي ملف
// بيتلمس أو بيتكتب.

use std::collections::BTreeMap;
use std::env;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use blake2::digest::{Update, VariableOutput};
use blake2::Blake2bVar;
use serde::Serialize;
use serde_json::Value;

const SKIP_DIR_NAMES: &[&str] = &[
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    "node_modules", "$recycle.bin", "system volume information", "windows.old",
    "recovery", "perflogs", "__pycache__", "site-packages", ".git",
];

#[derive(Serialize)]
struct FileInfo {
    s: u64,
    m: i64,
    h: Option<String>,
}

#[derive(Serialize)]
struct Out {
    files: BTreeMap<String, FileInfo>,
    skipped: Vec<(String, String)>,
    total_bytes: u64,
    dirs: u64,
    roots: Vec<String>,
    missing_roots: Vec<String>,
    excluded_dirs: u64,
    hidden_files: u64,
    cloud_skipped: u64,
    duration: f64,
    walker: &'static str,
}

const RECALL_ON_DATA_ACCESS: u32 = 0x400000;

#[cfg(windows)]
fn is_cloud_placeholder(md: &fs::Metadata) -> bool {
    // ملف على السحابة مش موجود على القرص (OneDrive Files On-Demand):
    // قرايته بتنزّله، فبنعدّه ونسيبه — نفس اللي ain.py بيعمله.
    use std::os::windows::fs::MetadataExt;
    md.file_attributes() & RECALL_ON_DATA_ACCESS != 0
}

#[cfg(not(windows))]
fn is_cloud_placeholder(_md: &fs::Metadata) -> bool {
    false
}

#[cfg(windows)]
fn is_hidden(md: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    md.file_attributes() & 0x2 != 0
}

#[cfg(not(windows))]
fn is_hidden(_md: &fs::Metadata) -> bool {
    false
}

fn skip_dir_reason(name: &str) -> Option<String> {
    let low = name.to_lowercase();
    if SKIP_DIR_NAMES.iter().any(|n| *n == low) {
        return Some(format!("فولدر مستثنى بالاسم ({})", name));
    }
    if low.starts_with('.') {
        return Some(format!("فولدر مخفي ({})", name));
    }
    if low.ends_with('~') {
        return Some(format!("نسخة مؤقتة ({})", name));
    }
    None
}

fn hash_file(path: &Path, limit: u64) -> Option<String> {
    let mut f = File::open(path).ok()?;
    let mut hasher = Blake2bVar::new(20).ok()?;
    let mut buf = vec![0u8; 256 * 1024];
    let mut total: u64 = 0;
    loop {
        let n = match f.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => n,
            Err(_) => return None,
        };
        total += n as u64;
        if total > limit {
            return None;
        }
        hasher.update(&buf[..n]);
    }
    let mut out = [0u8; 20];
    hasher.finalize_variable(&mut out).ok()?;
    Some(out.iter().map(|b| format!("{:02x}", b)).collect())
}

fn mtime_secs(md: &fs::Metadata) -> i64 {
    match md.modified() {
        Ok(t) => match t.duration_since(std::time::UNIX_EPOCH) {
            Ok(d) => d.as_secs() as i64,
            Err(_) => 0,
        },
        Err(_) => 0,
    }
}

fn main() {
    let mut roots: Vec<String> = Vec::new();
    let mut hash_max_bytes: u64 = 8 * 1024 * 1024;
    let mut cache_path: Option<PathBuf> = None;

    let args: Vec<String> = env::args().skip(1).collect();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--root" => {
                i += 1;
                if i < args.len() {
                    roots.push(args[i].clone());
                }
            }
            "--hash-max-bytes" => {
                i += 1;
                if i < args.len() {
                    hash_max_bytes = args[i].parse().unwrap_or(hash_max_bytes);
                }
            }
            "--hash-cache" => {
                i += 1;
                if i < args.len() {
                    cache_path = Some(PathBuf::from(&args[i]));
                }
            }
            "--version" => {
                println!("ain_walk {}", env!("CARGO_PKG_VERSION"));
                return;
            }
            other => {
                eprintln!("خيار مش معروف: {}", other);
                std::process::exit(2);
            }
        }
        i += 1;
    }
    if roots.is_empty() {
        eprintln!("محتاج مسار واحد على الأقل: --root <path>");
        std::process::exit(2);
    }

    // الكاش: نفس شكل hashes.json بتاع البايثون: {path: [size, mtime, digest]}
    let mut cache: BTreeMap<String, (u64, i64, String)> = BTreeMap::new();
    if let Some(p) = &cache_path {
        if let Ok(text) = fs::read_to_string(p) {
            if let Ok(v) = serde_json::from_str::<Value>(&text) {
                if let Some(map) = v.as_object() {
                    for (k, item) in map {
                        if let Some(arr) = item.as_array() {
                            if arr.len() == 3 {
                                let s = arr[0].as_u64().unwrap_or(0);
                                let m = arr[1].as_i64().unwrap_or(0);
                                if let Some(h) = arr[2].as_str() {
                                    cache.insert(k.clone(), (s, m, h.to_string()));
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    let started = Instant::now();
    let mut out = Out {
        files: BTreeMap::new(),
        skipped: Vec::new(),
        total_bytes: 0,
        dirs: 0,
        roots: Vec::new(),
        missing_roots: Vec::new(),
        excluded_dirs: 0,
        hidden_files: 0,
        cloud_skipped: 0,
        duration: 0.0,
        walker: "rust",
    };

    for root in &roots {
        let path = PathBuf::from(root);
        let meta = match fs::metadata(&path) {
            Ok(m) => m,
            Err(_) => {
                out.missing_roots.push(root.clone());
                continue;
            }
        };
        if !meta.is_dir() {
            out.missing_roots.push(root.clone());
            continue;
        }
        out.roots.push(root.clone());

        let mut stack: Vec<PathBuf> = vec![path];
        while let Some(current) = stack.pop() {
            let entries = match fs::read_dir(&current) {
                Ok(e) => e,
                Err(err) => {
                    let reason = match err.kind() {
                        io::ErrorKind::PermissionDenied => {
                            "الويندوز رفض القراءة (صلاحيات)".to_string()
                        }
                        _ => format!("مقدرتش أقرا: {}", err),
                    };
                    out.skipped.push((current.to_string_lossy().to_string(), reason));
                    continue;
                }
            };
            out.dirs += 1;
            for entry in entries {
                let entry = match entry {
                    Ok(e) => e,
                    Err(err) => {
                        out.skipped
                            .push((current.to_string_lossy().to_string(), format!("مقدرتش أقرا: {}", err)));
                        continue;
                    }
                };
                let name = entry.file_name().to_string_lossy().to_string();
                let ftype = match entry.file_type() {
                    Ok(t) => t,
                    Err(_) => {
                        out.skipped.push((
                            entry.path().to_string_lossy().to_string(),
                            "مقدرتش أقرا بيانات الملف".to_string(),
                        ));
                        continue;
                    }
                };
                if ftype.is_symlink() {
                    continue;
                }
                if ftype.is_dir() {
                    if skip_dir_reason(&name).is_some() {
                        out.excluded_dirs += 1;
                        continue;
                    }
                    match entry.metadata() {
                        Ok(md) => {
                            if is_hidden(&md) {
                                out.excluded_dirs += 1;
                                continue;
                            }
                        }
                        Err(_) => {}
                    }
                    stack.push(entry.path());
                    continue;
                }
                if !ftype.is_file() {
                    continue;
                }
                let md = match entry.metadata() {
                    Ok(m) => m,
                    Err(_) => {
                        out.skipped.push((
                            entry.path().to_string_lossy().to_string(),
                            "مقدرتش أقرا بيانات الملف".to_string(),
                        ));
                        continue;
                    }
                };
                if is_hidden(&md) {
                    out.hidden_files += 1;
                    continue;
                }
                if is_cloud_placeholder(&md) {
                    out.cloud_skipped += 1;
                    continue;
                }
                let size = md.len();
                let mtime = mtime_secs(&md);
                let path_text = entry.path().to_string_lossy().to_string();
                let mut digest: Option<String> = None;
                if size <= hash_max_bytes {
                    if let Some((cs, cm, ch)) = cache.get(&path_text) {
                        if *cs == size && *cm == mtime {
                            digest = Some(ch.clone());
                        }
                    }
                    if digest.is_none() {
                        digest = hash_file(&entry.path(), hash_max_bytes);
                    }
                }
                out.total_bytes += size;
                out.files.insert(path_text, FileInfo { s: size, m: mtime, h: digest });
            }
        }
    }

    out.duration = started.elapsed().as_secs_f64();

    let stdout = io::stdout();
    let mut handle = io::BufWriter::new(stdout.lock());
    if serde_json::to_writer(&mut handle, &out).is_err() {
        eprintln!("مقدرتش أكتب النتيجة");
        std::process::exit(1);
    }
    let _ = handle.write_all(b"\n");
    let _ = handle.flush();
}
