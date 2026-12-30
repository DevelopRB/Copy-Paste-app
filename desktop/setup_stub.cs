using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Net;
using System.Windows.Forms;

internal static class Program
{
    private const string Version = "__VERSION__";
    private const string Repo = "DevelopRB/Copy-Paste-app";

    [STAThread]
    private static int Main(string[] args)
    {
        bool silent = HasArg(args, "--silent");
        try
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            if (!HasArg(args, "--continued"))
            {
                Relaunch(args);
                return 0;
            }
            string installer = ResolveInstaller();
            StartInstaller(installer, silent);
            return 0;
        }
        catch (Exception ex)
        {
            Log(ex.GetType().Name + ": " + ex.Message);
            if (!silent)
            {
                MessageBox.Show(ex.Message, "File Tracking Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            return 1;
        }
    }

    private static void Relaunch(string[] args)
    {
        string exe = CurrentExe();
        string command = Quote(exe) + " --continued";
        foreach (string arg in args)
        {
            if (!string.Equals(arg, "--continued", StringComparison.OrdinalIgnoreCase))
            {
                command += " " + Quote(arg);
            }
        }
        using (ManagementClass processClass = new ManagementClass(@"\\.\root\cimv2:Win32_Process"))
        {
            ManagementBaseObject inputs = processClass.GetMethodParameters("Create");
            inputs["CommandLine"] = command;
            ManagementBaseObject outputs = processClass.InvokeMethod("Create", inputs, null);
            int result = Convert.ToInt32(outputs["ReturnValue"]);
            if (result != 0)
            {
                throw new InvalidOperationException("Windows could not restart the installer (" + result + ").");
            }
        }
        Log("Setup relaunched outside the running app");
    }

    private static string ResolveInstaller()
    {
        string beside = Path.Combine(Path.GetDirectoryName(CurrentExe()) ?? "", "FileTrack-Install.exe");
        if (IsComplete(beside))
        {
            return beside;
        }
        string downloaded = Path.Combine(DataDir(), "FileTrack-Install-" + Version + ".exe");
        if (!IsComplete(downloaded))
        {
            Log("Downloading the installer");
            Download("https://github.com/" + Repo + "/releases/download/v" + Version + "/FileTrack-Install.exe", downloaded);
        }
        if (!IsComplete(downloaded))
        {
            throw new InvalidOperationException("The installer download is incomplete.");
        }
        return downloaded;
    }

    private static void StartInstaller(string installer, bool silent)
    {
        string arguments = "--continued";
        if (silent)
        {
            arguments += " --silent";
        }
        ProcessStartInfo start = new ProcessStartInfo();
        start.FileName = installer;
        start.Arguments = arguments;
        start.WorkingDirectory = Path.GetDirectoryName(installer) ?? "";
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        Process process = Process.Start(start);
        if (process == null)
        {
            throw new InvalidOperationException("The installer could not be started.");
        }
        Log("Installer started");
    }

    private static void Download(string url, string target)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(target) ?? DataDir());
        string partial = target + ".partial";
        HttpWebRequest request = (HttpWebRequest)WebRequest.Create(url);
        request.UserAgent = "FileTrack";
        request.AllowAutoRedirect = true;
        request.Timeout = 180000;
        using (HttpWebResponse response = (HttpWebResponse)request.GetResponse())
        {
            string finalHost = response.ResponseUri.Host ?? "";
            if (finalHost.IndexOf("github.com", StringComparison.OrdinalIgnoreCase) < 0
                && finalHost.IndexOf("githubusercontent.com", StringComparison.OrdinalIgnoreCase) < 0)
            {
                throw new InvalidOperationException("The update download left GitHub.");
            }
            using (Stream input = response.GetResponseStream())
            using (FileStream output = File.Create(partial))
            {
                if (input == null)
                {
                    throw new InvalidOperationException("The installer download returned no data.");
                }
                input.CopyTo(output);
            }
        }
        if (File.Exists(target))
        {
            File.Delete(target);
        }
        File.Move(partial, target);
    }

    private static bool IsComplete(string path)
    {
        return File.Exists(path) && new FileInfo(path).Length > 1024;
    }

    private static bool HasArg(string[] args, string name)
    {
        foreach (string arg in args)
        {
            if (string.Equals(arg, name, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }
        return false;
    }

    private static string CurrentExe()
    {
        return Process.GetCurrentProcess().MainModule.FileName;
    }

    private static string DataDir()
    {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FileTrack");
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static void Log(string message)
    {
        string folder = DataDir();
        Directory.CreateDirectory(folder);
        File.AppendAllText(
            Path.Combine(folder, "setup.log"),
            DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + message + Environment.NewLine
        );
    }
}
