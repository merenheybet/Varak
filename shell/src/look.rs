//! What makes the window look like others on this Mac. If a later macOS no longer knows
//! one of these settings, the interface falls back to plain surfaces and a blue accent.

use objc2::runtime::{AnyObject, NSObjectProtocol};
use objc2::{sel, MainThreadMarker, MainThreadOnly};
use objc2_app_kit::{NSToolbar, NSWindow, NSWindowToolbarStyle};
use objc2_foundation::{ns_string, NSNumber, NSObjectNSKeyValueCoding};
use objc2_web_kit::WKWebView;
use tauri::WebviewWindow;

pub const REPORT: &str = "(() => { const box = document.createElement('i'); \
     box.style.background = 'var(--accent)'; document.body.append(box); \
     const accent = getComputedStyle(box).backgroundColor; box.remove(); return { accent, \
     glass: CSS.supports('-apple-visual-effect', '-apple-system-glass-material'), \
     surfaces: document.querySelectorAll('.glass').length, \
     classes: document.documentElement.className }; })()";

/// Lets the page use the accent colour of System Settings and the glass of macOS. Web
/// pages usually cannot, so that they learn nothing about the user. This one is our own.
pub fn follow_system(window: &WebviewWindow) -> tauri::Result<()> {
    window.with_webview(|view| {
        // SAFETY: Tauri runs this on the main thread, and both pointers live as long as
        // the window. The key is only set if this version of WebKit has it.
        unsafe {
            let web: &WKWebView = &*view.inner().cast();
            let preferences = web.configuration().preferences();
            if preferences.respondsToSelector(sel!(_setUseSystemAppearance:)) {
                let yes = NSNumber::new_bool(true);
                let yes: &AnyObject = &yes;
                preferences.setValue_forKey(Some(yes), ns_string!("useSystemAppearance"));
            }
            // An empty toolbar. With one, macOS rounds the corners of the window as in
            // its own apps, and puts the window's buttons in line with ours.
            let main = MainThreadMarker::new_unchecked();
            let frame: &NSWindow = &*view.ns_window().cast();
            let bar = NSToolbar::initWithIdentifier(NSToolbar::alloc(main), ns_string!("main"));
            frame.setToolbar(Some(&bar));
            frame.setToolbarStyle(NSWindowToolbarStyle::Unified);
        }
    })
}

/// In full screen, the empty toolbar would cover ours, and there are no window buttons.
pub fn resized(window: &WebviewWindow) {
    let full = window.is_fullscreen().unwrap_or(false);
    let _ = window.with_webview(move |view| {
        // SAFETY: as above.
        unsafe {
            let frame: &NSWindow = &*view.ns_window().cast();
            if let Some(bar) = frame.toolbar() {
                if bar.isVisible() == full {
                    bar.setVisible(!full);
                }
            }
        }
    });
    let _ = window.eval(format!(
        "document.documentElement.classList.toggle('full-screen', {full})"
    ));
}
