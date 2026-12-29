//! The menu bar. It only passes commands on: what they do is up to the interface, which
//! uses the same names for its own buttons and shortcuts (commands.svelte.ts).

use tauri::menu::{
    AboutMetadata, IsMenuItem, Menu, MenuItem, MenuItemKind, PredefinedMenuItem, Submenu,
};
use tauri::{AppHandle, Manager, Runtime};

/// Name, title and shortcut. Those with `true` need an open document.
type Entry = (&'static str, &'static str, &'static str, bool);

const FILE: [Entry; 2] = [
    ("open", "Open…", "CmdOrCtrl+O", false),
    ("library", "Show All Files", "Shift+CmdOrCtrl+O", false),
];
const FILE_DOCUMENT: [Entry; 2] = [
    ("close", "Close Document", "CmdOrCtrl+W", true),
    ("export", "Export…", "Shift+CmdOrCtrl+E", true),
];
const UNDO: [Entry; 2] = [
    ("undo", "Undo", "CmdOrCtrl+Z", false),
    ("redo", "Redo", "Shift+CmdOrCtrl+Z", false),
];
const VIEW: [Entry; 5] = [
    ("lines", "Text as Lines", "CmdOrCtrl+1", true),
    ("full", "Full Text", "CmdOrCtrl+2", true),
    ("both", "Scan and Text", "CmdOrCtrl+3", true),
    ("scan", "Scan Only", "CmdOrCtrl+4", true),
    ("text", "Text Only", "CmdOrCtrl+5", true),
];
const SIZE: [Entry; 3] = [
    ("larger", "Larger Text", "CmdOrCtrl+Plus", true),
    ("smaller", "Smaller Text", "CmdOrCtrl+-", true),
    ("normal", "Actual Text Size", "CmdOrCtrl+0", true),
];
const PANELS: [Entry; 3] = [
    ("sidebar", "Hide Sidebar", "Ctrl+Cmd+S", true),
    ("highlights", "Show Highlights", "Shift+CmdOrCtrl+H", true),
    ("chat", "Show Chat", "Shift+CmdOrCtrl+K", true),
];
const WORDS: [Entry; 3] = [
    ("next", "Next Marked Word", "CmdOrCtrl+;", true),
    ("previous", "Previous Marked Word", "Shift+CmdOrCtrl+;", true),
    ("settle", "Confirm Marked Word", "CmdOrCtrl+Enter", true),
];

fn add<R: Runtime>(
    app: &AppHandle<R>,
    menu: &Submenu<R>,
    entries: &[Entry],
) -> tauri::Result<()> {
    for (id, title, keys, needs_document) in entries {
        // Ctrl+Cmd only exists on the Mac.
        let keys = if cfg!(target_os = "macos") || !keys.contains("Cmd+S") {
            Some(*keys)
        } else {
            None
        };
        menu.append(&MenuItem::with_id(app, *id, title, !needs_document, keys)?)?;
    }
    Ok(())
}

pub fn build<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let line = || PredefinedMenuItem::separator(app);
    let settings = MenuItem::with_id(app, "settings", "Settings…", true, Some("CmdOrCtrl+,"))?;
    let menu = Menu::new(app)?;

    #[cfg(target_os = "macos")]
    {
        let own = Submenu::new(app, "OCRLLM", true)?;
        let items: [&dyn IsMenuItem<R>; 11] = [
            &PredefinedMenuItem::about(app, None, Some(AboutMetadata::default()))?,
            &line()?,
            &settings,
            &line()?,
            &PredefinedMenuItem::services(app, None)?,
            &line()?,
            &PredefinedMenuItem::hide(app, None)?,
            &PredefinedMenuItem::hide_others(app, None)?,
            &PredefinedMenuItem::show_all(app, None)?,
            &line()?,
            &PredefinedMenuItem::quit(app, None)?,
        ];
        own.append_items(&items)?;
        menu.append(&own)?;
    }

    let file = Submenu::new(app, "File", true)?;
    add(app, &file, &FILE)?;
    file.append(&line()?)?;
    add(app, &file, &FILE_DOCUMENT)?;
    #[cfg(not(target_os = "macos"))]
    {
        file.append(&line()?)?;
        file.append(&settings)?;
        file.append(&PredefinedMenuItem::quit(app, None)?)?;
    }

    let edit = Submenu::new(app, "Edit", true)?;
    add(app, &edit, &UNDO)?;
    edit.append(&line()?)?;
    edit.append(&PredefinedMenuItem::cut(app, None)?)?;
    edit.append(&PredefinedMenuItem::copy(app, None)?)?;
    edit.append(&PredefinedMenuItem::paste(app, None)?)?;
    edit.append(&PredefinedMenuItem::select_all(app, None)?)?;
    edit.append(&line()?)?;
    add(app, &edit, &[("find", "Find and Replace…", "CmdOrCtrl+F", true)])?;

    let view = Submenu::new(app, "View", true)?;
    add(app, &view, &VIEW)?;
    view.append(&line()?)?;
    add(app, &view, &SIZE)?;
    view.append(&line()?)?;
    add(app, &view, &PANELS)?;
    view.append(&line()?)?;
    view.append(&PredefinedMenuItem::fullscreen(app, None)?)?;

    let document = Submenu::new(app, "Document", true)?;
    add(app, &document, &WORDS)?;
    document.append(&line()?)?;
    document.append(&MenuItem::with_id(
        app,
        "pause",
        "Pause Reading",
        true,
        None::<&str>,
    )?)?;

    let window = Submenu::with_items(
        app,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(app, None)?,
            &PredefinedMenuItem::maximize(app, None)?,
        ],
    )?;
    for part in [&file, &edit, &view, &document, &window] {
        menu.append(part)?;
    }
    Ok(menu)
}

/// Hands a chosen menu item to the interface.
pub fn chosen<R: Runtime>(app: &AppHandle<R>, id: &str) {
    if let Some(window) = app.get_webview_window("main") {
        let name = serde_json::json!(id);
        let _ = window.eval(format!(
            "window.dispatchEvent(new CustomEvent('ocrllm-command', {{ detail: {name} }}))"
        ));
    }
}

/// Dims items that make no sense now, and gives others their current title.
#[tauri::command]
pub fn update_menu(app: AppHandle, state: serde_json::Value) -> Result<(), String> {
    let Some(menu) = app.menu() else {
        return Ok(());
    };
    let open = state["document"].as_bool().unwrap_or(false);
    if std::env::var_os("OCRLLM_DEBUG").is_some() {
        eprintln!("menu: {state}");
    }
    let groups = [
        &FILE_DOCUMENT[..],
        &VIEW[..],
        &SIZE[..],
        &PANELS[..],
        &WORDS[..],
        &[("find", "", "", true)],
        &[("pause", "", "", false)],
    ];
    for (id, _, _, needs_document) in groups.into_iter().flatten() {
        let Some(item) = find(&menu, id) else {
            continue;
        };
        if *needs_document {
            item.set_enabled(open).map_err(|x| x.to_string())?;
        }
        if let Some(title) = state[*id].as_str() {
            item.set_text(title).map_err(|x| x.to_string())?;
        }
    }
    Ok(())
}

fn find<R: Runtime>(menu: &Menu<R>, id: &str) -> Option<MenuItem<R>> {
    menu.items().ok()?.into_iter().find_map(|part| match part {
        MenuItemKind::Submenu(inner) => inner.get(id)?.as_menuitem().cloned(),
        _ => None,
    })
}
