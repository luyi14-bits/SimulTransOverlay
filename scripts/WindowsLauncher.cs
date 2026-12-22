// Windows 10/11 include .NET Framework 4.x. This entry point runs before
// the native Python interpreter needs a Visual C++ runtime.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class WindowsLauncher
{
    private const string Help = "https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist";
    internal static readonly Version Required = new Version(14, 51, 36231, 0);
    private static readonly string[] Libraries = {
        "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
        "vcruntime140.dll", "vcruntime140_1.dll", "vcomp140.dll"
    };

    // The x64 launcher uses the native system directory even on a mixed installation.
    private static Version Detect(string directory)
    {
        Version lowest = null;
        foreach (string name in Libraries)
        {
            string path = Path.Combine(directory, name);
            if (!File.Exists(path)) return null;
            FileVersionInfo file = FileVersionInfo.GetVersionInfo(path);
            Version version = new Version(file.FileMajorPart, file.FileMinorPart,
                                          file.FileBuildPart, file.FilePrivatePart);
            if (lowest == null || version < lowest) lowest = version;
        }
        return lowest;
    }

    private static int Report(string[] args, Version detected, string error)
    {
        string json = new JavaScriptSerializer().Serialize(new {
            ok = error == null, error = error, required_runtime = Required.ToString(),
            detected_runtime = detected == null ? null : detected.ToString(),
            help_url = Help
        });
        string path = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == "--report" && i + 1 < args.Length) path = args[++i];
            else if (args[i].StartsWith("--report=", StringComparison.Ordinal))
                path = args[i].Substring("--report=".Length);
        }
        byte[] bytes = new UTF8Encoding(false).GetBytes(json + Environment.NewLine);
        if (path != null)
        {
            path = Path.GetFullPath(path);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllBytes(path, bytes);
        }
        // WinExe has no console when double-clicked. A CLI caller may pipe stdout.
        Stream output = Console.OpenStandardOutput();
        if (output.CanWrite) output.Write(bytes, 0, bytes.Length);
        return error == null ? 0 : 2;
    }

    private static string Arguments(string[] args)
    {
        // .NET Framework predates ArgumentList. Escape for the Windows CRT parser,
        // including empty arguments and runs of backslashes before a closing quote.
        StringBuilder result = new StringBuilder();
        foreach (string arg in args)
        {
            if (result.Length > 0) result.Append(' ');
            result.Append('"');
            int slashes = 0;
            foreach (char c in arg)
            {
                if (c == '\\') { slashes++; continue; }
                result.Append('\\', c == '"' ? 2 * slashes + 1 : slashes);
                result.Append(c);
                slashes = 0;
            }
            result.Append('\\', 2 * slashes).Append('"');
        }
        return result.ToString();
    }

    internal static int Run(string[] args, string systemDirectory)
    {
        Version detected = Detect(systemDirectory);
        if (detected == null || detected < Required)
        {
            string error = "需要 Microsoft Visual C++ v14 x64 运行库 " + Required +
                " 或更高版本。\n当前检测结果为 " + (detected == null ? "组件不完整" : detected.ToString()) +
                "。\n请从微软官网安装最新的 x64 版本后重试。离线电脑可从其他电脑携带官方安装程序。";
            if (args.Length != 0) return Report(args, detected, error);
            DialogResult answer = MessageBox.Show(error + "\n\n现在打开微软官方下载说明页吗？",
                "SimulTransOverlay", MessageBoxButtons.YesNo, MessageBoxIcon.Information,
                MessageBoxDefaultButton.Button2);
            if (answer == DialogResult.Yes)
                Process.Start(new ProcessStartInfo(Help) { UseShellExecute = true });
            return 2;
        }
        if (Array.IndexOf(args, "--check-runtime") >= 0) return Report(args, detected, null);
        string core = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "_internal", "SimulTransOverlay.exe");
        var start = new ProcessStartInfo(core, Arguments(args)) {
            WorkingDirectory = Environment.CurrentDirectory, UseShellExecute = false, CreateNoWindow = true
        };
        using (Process child = Process.Start(start))
        {
            child.WaitForExit();
            return child.ExitCode;
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        try { return Run(args, Environment.SystemDirectory); }
        catch (Exception ex)
        {
            string error = "启动失败，请检查解压目录和文件权限。\n" + ex.Message;
            if (args.Length == 0)
                MessageBox.Show(error, "SimulTransOverlay", MessageBoxButtons.OK, MessageBoxIcon.Error);
            else
            {
                try { return Report(args, null, error); }
                catch (Exception) { Console.Error.WriteLine(error); }
            }
            return 2;
        }
    }
}
