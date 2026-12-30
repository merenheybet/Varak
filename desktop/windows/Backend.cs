// Starts the Python backend and stops it again. Everything about documents happens there.
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Security.Cryptography;

namespace Ocrllm;

internal sealed class Backend : IDisposable
{
    private readonly Process process;
    public Uri Address { get; }
    public string Token { get; } = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));

    /// <summary>The nearest "backend" folder at or above the program, or the one that is set.</summary>
    public static string FindFolder()
    {
        if (Environment.GetEnvironmentVariable("OCRLLM_BACKEND_FOLDER") is { Length: > 0 } known) return known;
        for (var folder = new DirectoryInfo(AppContext.BaseDirectory); folder != null; folder = folder.Parent)
            if (Directory.Exists(Path.Combine(folder.FullName, "backend", "src", "ocrllm"))) return Path.Combine(folder.FullName, "backend");
        throw new InvalidOperationException("The backend folder was not found. Keep the program inside the project folder, or set OCRLLM_BACKEND_FOLDER.");
    }

    /// <summary>log gets every line that the backend writes.</summary>
    public Backend(string folder, Action<string>? log = null)
    {
        var python = OperatingSystem.IsWindows() ? Path.Combine(folder, ".venv", "Scripts", "python.exe") : Path.Combine(folder, ".venv", "bin", "python");
        if (!File.Exists(python)) throw new InvalidOperationException($"The backend is not set up yet. Run setup.ps1 first.\n\nMissing: {python}");
        using (var probe = new TcpListener(IPAddress.Loopback, 0))
        {
            probe.Start();
            Address = new Uri($"http://127.0.0.1:{((IPEndPoint)probe.LocalEndpoint).Port}/");
        }
        var start = new ProcessStartInfo(python)
        {
            WorkingDirectory = folder,
            UseShellExecute = false,
            CreateNoWindow = true,
            // The backend stops when this pipe closes, even if the app crashes.
            RedirectStandardInput = true,
            // A program with windows has no console on Windows. Python would find no place
            // to write to and stop, so its messages are read here.
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = System.Text.Encoding.UTF8,
            StandardErrorEncoding = System.Text.Encoding.UTF8,
        };
        foreach (var part in new[] { "-m", "ocrllm", "--with-parent", "--port", Address.Port.ToString() }) start.ArgumentList.Add(part);
        start.Environment["OCRLLM_TOKEN"] = Token;
        start.Environment["PYTHONUTF8"] = "1";
        process = Process.Start(start) ?? throw new InvalidOperationException("Python could not be started.");
        process.OutputDataReceived += (_, e) => { if (e.Data != null) log?.Invoke(e.Data); };
        process.ErrorDataReceived += (_, e) => { if (e.Data != null) log?.Invoke(e.Data); };
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
    }

    public async Task WaitUntilReady()
    {
        using var client = new HttpClient(new SocketsHttpHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(2) };
        client.DefaultRequestHeaders.Authorization = new("Bearer", Token);
        for (var round = 0; round < 1200; round++)
        {
            try { using var answer = await client.GetAsync(new Uri(Address, "api/v1/queue")); if (answer.IsSuccessStatusCode) return; }
            catch (Exception problem) when (problem is HttpRequestException or TaskCanceledException) { }
            if (process.HasExited) throw new InvalidOperationException($"The backend stopped with code {process.ExitCode}.");
            await Task.Delay(50);
        }
        throw new InvalidOperationException("The backend did not start in time.");
    }

    /// <summary>Asks the backend to stop and to unload its models, and waits for that.</summary>
    public void Dispose()
    {
        try { process.StandardInput.Close(); } catch (InvalidOperationException) { }
        if (!process.WaitForExit(10_000)) process.Kill(entireProcessTree: true);
        process.Dispose();
    }
}
