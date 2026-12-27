// The window around the app. It starts the backend and tells the interface where to
// find it. Everything about documents happens in the backend.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::error::Error;
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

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
            WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title("OCRLLM")
                .inner_size(1440.0, 900.0)
                .min_inner_size(900.0, 500.0)
                .initialization_script(format!("window.OCRLLM = {address};"))
                // Lets the page itself receive dropped files.
                .disable_drag_drop_handler()
                .build()?;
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
