using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace ScreenGeminiLauncher
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string appDir = ResolveAppDir();
            if (appDir == null)
            {
                MessageBox.Show(
                    "找不到主程序 app.py，请重新运行 install_app.ps1 安装。",
                    "屏识 AI",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }

            string pyExe = ResolvePythonExe();
            if (pyExe == null)
            {
                MessageBox.Show(
                    "未找到 Python 3 运行环境 (pythonw.exe / pyw.exe / python.exe)。\n请先安装 Python 3.10+。",
                    "屏识 AI",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }

            string appPy = Path.Combine(appDir, "app.py");
            StringBuilder argBuilder = new StringBuilder();
            argBuilder.Append(QuoteArg(appPy));
            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    argBuilder.Append(' ');
                    argBuilder.Append(QuoteArg(args[i]));
                }
            }

            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = pyExe;
                psi.Arguments = argBuilder.ToString();
                psi.WorkingDirectory = appDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                Process.Start(psi);
                return 0;
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "启动 屏识 AI 失败：\n" + ex.Message,
                    "屏识 AI",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }
        }

        private static string ResolveAppDir()
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            if (!string.IsNullOrEmpty(baseDir) && File.Exists(Path.Combine(baseDir, "app.py")))
            {
                return baseDir;
            }
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string installedDir = Path.Combine(localApp, @"Programs\ScreenGeminiSidebar");
            if (File.Exists(Path.Combine(installedDir, "app.py")))
            {
                return installedDir;
            }
            return null;
        }

        private static string ResolvePythonExe()
        {
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string pyRoot = Path.Combine(localApp, @"Programs\Python");
            if (Directory.Exists(pyRoot))
            {
                try
                {
                    string[] dirs = Directory.GetDirectories(pyRoot, "Python3*");
                    Array.Sort(dirs, StringComparer.OrdinalIgnoreCase);
                    for (int i = dirs.Length - 1; i >= 0; i--)
                    {
                        string candidate = Path.Combine(dirs[i], "pythonw.exe");
                        if (File.Exists(candidate))
                        {
                            return candidate;
                        }
                    }
                }
                catch
                {
                    // Ignore inaccessible directories
                }
            }

            string winDir = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            string pywLauncher = Path.Combine(winDir, "pyw.exe");
            if (File.Exists(pywLauncher))
            {
                return pywLauncher;
            }

            string foundW = FindOnPath("pythonw.exe");
            if (foundW != null)
            {
                return foundW;
            }
            return FindOnPath("python.exe");
        }

        private static string FindOnPath(string exeName)
        {
            string pathEnv = Environment.GetEnvironmentVariable("PATH");
            if (string.IsNullOrEmpty(pathEnv))
            {
                return null;
            }
            string[] dirs = pathEnv.Split(';');
            for (int i = 0; i < dirs.Length; i++)
            {
                string d = dirs[i];
                if (string.IsNullOrEmpty(d))
                {
                    continue;
                }
                d = d.Trim().Trim('"');
                if (d.Length == 0)
                {
                    continue;
                }
                try
                {
                    string candidate = Path.Combine(d, exeName);
                    if (File.Exists(candidate))
                    {
                        return candidate;
                    }
                }
                catch
                {
                    // Ignore malformed PATH segments
                }
            }
            return null;
        }

        private static string QuoteArg(string value)
        {
            if (value == null)
            {
                return "\"\"";
            }
            if (value.IndexOf(' ') < 0 && value.IndexOf('"') < 0)
            {
                return value;
            }
            return "\"" + value.Replace("\"", "\\\"") + "\"";
        }
    }
}
