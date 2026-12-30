// The window around the interface on Windows. See desktop/README.md.
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Media;
using System.Windows.Shell;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using Microsoft.Win32;

namespace Ocrllm;

internal static class Program
{
    // The same folder in which the backend keeps the documents.
    public static readonly string Folder = Environment.GetEnvironmentVariable("OCRLLM_DATA") is { Length: > 0 } own ? own
        : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OCRLLM");

    public static void Log(Exception problem)
    {
        try { File.AppendAllText(Path.Combine(Folder, "app.log"), $"{DateTime.Now:s} {problem}\n\n"); } catch (IOException) { }
    }

    [STAThread]
    private static void Main(string[] files)
    {
        Directory.CreateDirectory(Folder);
        Backend? backend = null;
        var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
        app.DispatcherUnhandledException += (_, e) => { Log(e.Exception); e.Handled = true; };
        app.Startup += async (_, _) =>
        {
            var window = new MainWindow();
            app.MainWindow = window;
            window.Show();
            try
            {
                var journal = TextWriter.Synchronized(new StreamWriter(Path.Combine(Folder, "backend.log")) { AutoFlush = true });
                backend = await Task.Run(() => new Backend(Backend.FindFolder(), journal.WriteLine));
                await backend.WaitUntilReady();
                await window.Begin(backend, files);
            }
            catch (Exception problem)
            {
                Log(problem);
                var text = problem is WebView2RuntimeNotFoundException
                    ? "The WebView2 runtime of Microsoft is missing. Install it with:\n\nwinget install Microsoft.EdgeWebView2Runtime"
                    : $"{problem.Message}\n\nDetails are in the files app.log and backend.log in {Folder}";
                MessageBox.Show(window, text, "OCRLLM cannot start", MessageBoxButton.OK, MessageBoxImage.Error);
                app.Shutdown(1);
            }
        };
        app.Exit += (_, _) => backend?.Dispose();
        app.Run();
    }
}

internal sealed class MainWindow : Window
{
    private readonly WebView2 page = new();
    private Uri? address;
    private bool ready, closing;

    public MainWindow()
    {
        Title = "OCRLLM";
        (Width, Height, MinWidth, MinHeight) = (1440, 900, 760, 480);
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        // The interface fills the whole frame and draws its own buttons. A narrow edge stays
        // free, where the window can be made larger or smaller.
        WindowChrome.SetWindowChrome(this, new WindowChrome { CaptionHeight = 0, ResizeBorderThickness = new(6), GlassFrameThickness = new(0, 0, 0, 1), UseAeroCaptionButtons = false });
        page.Margin = new(4);
        Content = page;
        Paint();
        StateChanged += (_, _) =>
        {
            // A maximized window is a little larger than the screen.
            page.Margin = WindowState == WindowState.Maximized ? new(SystemParameters.WindowResizeBorderThickness.Left + 4) : new(4);
        };
        SystemEvents.UserPreferenceChanged += Changed;
        Closed += (_, _) => SystemEvents.UserPreferenceChanged -= Changed;
        Closing += (_, e) =>
        {
            if (closing || !ready) return;
            // Saves a line that is still being typed in, and waits for that.
            e.Cancel = true;
            closing = true;
            Finish();
        };
    }

    private async void Finish()
    {
        try
        {
            var work = page.CoreWebView2.CallDevToolsProtocolMethodAsync("Runtime.evaluate", """{"expression":"window.OCRLLM.finish?.()","awaitPromise":true}""");
            await Task.WhenAny(work, Task.Delay(5000));
        }
        catch (Exception problem) { Program.Log(problem); }
        Close();
    }

    // Colours

    private static bool Dark => Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1) is 0;
    private static string Accent { get { var c = SystemColors.AccentColor; return $"#{c.R:x2}{c.G:x2}{c.B:x2}"; } }

    /// <summary>The colour of the desk in the interface, for the edge and until it is loaded.</summary>
    private void Paint()
    {
        var desk = Dark ? Color.FromRgb(0x13, 0x14, 0x16) : Color.FromRgb(0xe7, 0xe9, 0xed);
        Background = new SolidColorBrush(desk);
        page.DefaultBackgroundColor = System.Drawing.Color.FromArgb(desk.R, desk.G, desk.B);
    }

    private void Changed(object sender, UserPreferenceChangedEventArgs e) => Dispatcher.BeginInvoke(() =>
    {
        Paint();
        if (ready) page.CoreWebView2.ExecuteScriptAsync($"document.documentElement.style.setProperty('--accent', '{Accent}')");
    });

    // Page

    public async Task Begin(Backend backend, string[] files)
    {
        await page.EnsureCoreWebView2Async(await CoreWebView2Environment.CreateAsync(null, Path.Combine(Program.Folder, "window")));
        var core = page.CoreWebView2;
        var settings = core.Settings;
        settings.AreBrowserAcceleratorKeysEnabled = false;
        settings.IsZoomControlEnabled = false;
        settings.IsPinchZoomEnabled = false;
        settings.IsStatusBarEnabled = false;
        settings.IsPasswordAutosaveEnabled = false;
        settings.IsGeneralAutofillEnabled = false;
        settings.IsNonClientRegionSupportEnabled = true;
        settings.AreDevToolsEnabled = Environment.GetEnvironmentVariable("OCRLLM_DEBUG") != null;

        // The interface gets the address of the backend, so that both belong together for the
        // browser. Its files come from the program folder and never reach the backend.
        address = new Uri(backend.Address, "ui/");
        var folder = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "interface")) + Path.DirectorySeparatorChar;
        core.AddWebResourceRequestedFilter($"{address}*", CoreWebView2WebResourceContext.All);
        core.WebResourceRequested += (_, e) =>
        {
            var name = Uri.UnescapeDataString(new Uri(e.Request.Uri).AbsolutePath["/ui/".Length..]);
            var file = Path.GetFullPath(Path.Combine(folder, name.Length == 0 ? "index.html" : name));
            var known = file.StartsWith(folder, StringComparison.OrdinalIgnoreCase) && File.Exists(file);
            var type = Path.GetExtension(file) switch { ".html" => "text/html; charset=utf-8", ".js" => "text/javascript", ".css" => "text/css", ".svg" => "image/svg+xml", _ => "application/octet-stream" };
            e.Response = known
                ? core.Environment.CreateWebResourceResponse(new MemoryStream(File.ReadAllBytes(file)), 200, "OK", $"Content-Type: {type}\nCache-Control: no-cache")
                : core.Environment.CreateWebResourceResponse(null, 404, "Not Found", "");
        };
        // The window only ever shows the interface.
        core.NavigationStarting += (_, e) => e.Cancel = !e.Uri.StartsWith(address.ToString(), StringComparison.Ordinal);
        core.NewWindowRequested += (_, e) => e.Handled = true;
        core.WebMessageReceived += Asked;
        core.ProcessFailed += (_, e) => { Program.Log(new InvalidOperationException($"The page failed: {e.ProcessFailedKind}")); if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) core.Reload(); };
        await core.AddScriptToExecuteOnDocumentCreatedAsync($$"""
            window.OCRLLM = { url: "", token: "{{backend.Token}}",
              window: (what) => chrome.webview.postMessage({ do: what }),
              save: (name, data) => new Promise((done, failed) => {
                const id = Math.random();
                const answer = (event) => {
                  if (event.data.id !== id) return;
                  chrome.webview.removeEventListener("message", answer);
                  if (event.data.problem) failed(event.data.problem); else done(event.data.name ?? null);
                };
                chrome.webview.addEventListener("message", answer);
                const reader = new FileReader();
                reader.onload = () => chrome.webview.postMessage({ do: "save", id, name, data: reader.result.slice(reader.result.indexOf(",") + 1) });
                reader.readAsDataURL(new Blob([data]));
              }) };
            document.documentElement.classList.add("on-windows");
            document.documentElement.style.setProperty("--accent", "{{Accent}}");
            """);
        core.NavigationCompleted += (_, _) =>
        {
            ready = true;
            foreach (var file in files.Where(File.Exists)) Give(file);
            files = [];
        };
        core.Navigate(address.ToString());
    }

    /// <summary>What the page asks for.</summary>
    private void Asked(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (JsonNode.Parse(e.WebMessageAsJson) is not JsonObject asked) return;
        switch ((string?)asked["do"])
        {
            case "minimize": WindowState = WindowState.Minimized; break;
            case "maximize": WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized; break;
            // Not from within this event, where the page still waits for its end.
            case "close": Dispatcher.BeginInvoke(new Action(Close)); break;
            case "save": Dispatcher.BeginInvoke(() => Save(asked)); break;
        }
    }

    private void Save(JsonObject asked)
    {
        var answer = new JsonObject { ["id"] = asked["id"]?.DeepClone() };
        try
        {
            var name = (string?)asked["name"] ?? "export";
            var end = Path.GetExtension(name).TrimStart('.');
            var dialog = new SaveFileDialog { FileName = name, DefaultExt = end, Filter = $"{end.ToUpperInvariant()}|*.{end}" };
            if (dialog.ShowDialog(this) == true)
            {
                File.WriteAllBytes(dialog.FileName, Convert.FromBase64String((string)asked["data"]!));
                answer["name"] = Path.GetFileName(dialog.FileName);
            }
        }
        catch (Exception problem) when (problem is IOException or UnauthorizedAccessException) { answer["problem"] = problem.Message; }
        page.CoreWebView2.PostWebMessageAsJson(answer.ToJsonString());
    }

    /// <summary>Hands a file to the page, such as one that was dropped on the program.</summary>
    private void Give(string file)
    {
        var (name, data) = (JsonSerializer.Serialize(Path.GetFileName(file)), Convert.ToBase64String(File.ReadAllBytes(file)));
        page.CoreWebView2.ExecuteScriptAsync($$"""dispatchEvent(new CustomEvent("ocrllm-file", { detail: new File([Uint8Array.from(atob("{{data}}"), (c) => c.charCodeAt(0))], {{name}}) }))""");
    }
}
