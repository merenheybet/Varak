// The window around the app. It starts the backend and tells the interface where to
// find it. Everything about documents happens in the backend.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(target_os = "macos")]
mod look;
mod menu;

use std::error::Error;
use std::fs::OpenOptions;
use std::io::{ErrorKind, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use percent_encoding::percent_decode;
use tauri::ipc::{InvokeBody, Request};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

/// Saves an exported file in the downloads folder, without replacing another one.
fn save_in(folder: &Path, name: &str, data: &[u8]) -> std::io::Result<PathBuf> {
    let name = Path::new(name).file_name().unwrap_or("export".as_ref());
    let name = Path::new(name);
    let stem = name.file_stem().unwrap_or_default().to_string_lossy();
    let end = name.extension().map(|x| format!(".{}", x.to_string_lossy()));
    let end = end.unwrap_or_default();
    for count in 1.. {
        let extra = if count > 1 { format!(" ({count})") } else { String::new() };
        let target = folder.join(format!("{stem}{extra}{end}"));
        match OpenOptions::new().write(true).create_new(true).open(&target) {
            Ok(mut file) => return file.write_all(data).map(|()| target),
            Err(problem) if problem.kind() == ErrorKind::AlreadyExists => continue,
            Err(problem) => return Err(problem),
        }
    }
    unreachable!()
}

#[tauri::command]
async fn save(app: tauri::AppHandle, request: Request<'_>) -> Result<String, String> {
    let InvokeBody::Raw(data) = request.body() else {
        return Err("no data".into());
    };
    let name = request.headers().get("name").ok_or("no name")?;
    let name = percent_decode(name.as_bytes()).decode_utf8_lossy();
    let folder = app.path().download_dir().map_err(|x| x.to_string())?;
    save_in(&folder, &name, data).map_err(|x| x.to_string())?;
    Ok("your Downloads folder".into())
}

struct Backend(Mutex<Option<Child>>);

fn random_token() -> Result<String, Box<dyn Error>> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|problem| problem.to_string())?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

/// Until there is an installer, the backend runs from the source folder.
fn backend_folder() -> PathBuf {
    std::env::var_os("OCRLLM_BACKEND_FOLDER")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../backend"))
}

fn start_backend(port: u16, token: &str) -> Result<Child, Box<dyn Error>> {
    let folder = backend_folder();
    let python = if cfg!(windows) {
        folder.join(".venv/Scripts/python.exe")
    } else {
        folder.join(".venv/bin/python")
    };
    let mut command = Command::new(&python);
    command
        .args(["-m", "ocrllm", "--with-parent", "--port", &port.to_string()])
        .env("OCRLLM_TOKEN", token)
        // The backend stops when this pipe closes, even if the window crashes.
        .stdin(Stdio::piped());
    if cfg!(target_os = "macos") {
        // Apps started from the Finder do not know where Homebrew keeps programs.
        let path = std::env::var("PATH").unwrap_or_default();
        command.env("PATH", format!("{path}:/opt/homebrew/bin:/usr/local/bin"));
    }
    command
        .spawn()
        .map_err(|problem| format!("cannot start {}: {problem}", python.display()).into())
}

fn wait_for(port: u16, backend: &mut Child) -> Result<(), Box<dyn Error>> {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(30) {
        if TcpStream::connect(("127.0.0.1", port)).is_ok() {
            return Ok(());
        }
        if let Some(status) = backend.try_wait()? {
            return Err(format!("the backend stopped: {status}").into());
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    Err("the backend did not start in time".into())
}

fn main() {
    let app = tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![save, menu::update_menu])
        .menu(menu::build)
        .on_menu_event(|app, event| menu::chosen(app, event.id().as_ref()))
        .setup(|app| {
            let port = TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port();
            let token = random_token()?;
            let mut backend = start_backend(port, &token)?;
            wait_for(port, &mut backend)?;
            app.manage(Backend(Mutex::new(Some(backend))));
            let address = serde_json::json!({
                "url": format!("http://127.0.0.1:{port}"),
                "token": token,
            });
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title("OCRLLM")
                .inner_size(1440.0, 900.0)
                .min_inner_size(900.0, 500.0)
                .initialization_script(format!(
                    "window.OCRLLM = {address}; window.OCRLLM.save = (name, data) => \
                     window.__TAURI_INTERNALS__.invoke('save', data, \
                     {{ headers: {{ name: encodeURIComponent(name) }} }}); \
                     window.OCRLLM.menu = (state) => \
                     window.__TAURI_INTERNALS__.invoke('update_menu', {{ state }}); \
                     if ({mac}) document.documentElement.classList.add('mac-window');",
                    mac = cfg!(target_os = "macos")
                ))
                // Lets the page itself receive dropped files.
                .disable_drag_drop_handler();
            // The toolbar of the interface reaches up to where the title bar would be.
            #[cfg(target_os = "macos")]
            let window = window
                .title_bar_style(tauri::TitleBarStyle::Overlay)
                .hidden_title(true);
            let window = window.build()?;
            #[cfg(target_os = "macos")]
            {
                look::follow_system(&window)?;
                let same = window.clone();
                window.on_window_event(move |event| {
                    if let tauri::WindowEvent::Resized(_) = event {
                        look::resized(&same);
                    }
                });
            }
            #[cfg(not(target_os = "macos"))]
            let _ = window;
            // Which parts of the system's look the page can use, for looking into problems.
            #[cfg(target_os = "macos")]
            if std::env::var_os("OCRLLM_DEBUG").is_some() {
                let view = app.get_webview_window("main").unwrap();
                std::thread::spawn(move || {
                    std::thread::sleep(Duration::from_secs(4));
                    let _ = view.eval_with_callback(look::REPORT, |x| eprintln!("look {x}"));
                });
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the window could not be opened");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            let backend = handle.state::<Backend>().0.lock().unwrap().take();
            if let Some(mut backend) = backend {
                // Closing the pipe asks the backend to stop and to unload its models.
                drop(backend.stdin.take());
                let start = Instant::now();
                while matches!(backend.try_wait(), Ok(None)) {
                    if start.elapsed() > Duration::from_secs(10) {
                        let _ = backend.kill();
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(50));
                }
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::save_in;

    #[test]
    fn exports_never_replace_a_file_or_leave_the_folder() {
        let folder = std::env::temp_dir().join(format!("ocrllm-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let first = save_in(&folder, "../a b.docx", b"1").unwrap();
        let second = save_in(&folder, "a b.docx", b"2").unwrap();
        assert_eq!(first, folder.join("a b.docx"));
        assert_eq!(second, folder.join("a b (2).docx"));
        assert_eq!(std::fs::read(first).unwrap(), b"1");
        std::fs::remove_dir_all(folder).unwrap();
    }
}
