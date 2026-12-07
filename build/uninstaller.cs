// MCTL 卸载器：删除安装目录、快捷方式与注册表项（支持 /S 静默）
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace MctlUninstall
{
    internal static class Program
    {
        private const string RegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\MCTL";
        private const string AppName = "MCTL";

        [STAThread]
        private static void Main(string[] args)
        {
            string self = Application.ExecutablePath;
            string dir = Path.GetDirectoryName(self).TrimEnd('\\');

            bool worker = args.Length >= 1 && args[0] == "--worker";
            bool silent = false;
            foreach (string a in args)
                if (a.Equals("/S", StringComparison.OrdinalIgnoreCase)) silent = true;

            if (worker)
            {
                Worker(args.Length >= 2 ? args[1] : dir);
                return;
            }

            if (!silent)
            {
                DialogResult r = MessageBox.Show(
                    "确定要卸载 MCTL 吗？\n\n" +
                    "将删除程序文件、汉化缓存与设置（输出目录里的汉化成果不会被删除）。\n\n安装位置：" + dir,
                    "卸载 MCTL", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2);
                if (r != DialogResult.Yes) return;
            }

            string pythonw = Path.Combine(dir, "python", "pythonw.exe");
            try
            {
                Process[] ps = Process.GetProcessesByName("pythonw");
                foreach (Process p in ps)
                {
                    try
                    {
                        string exe = p.MainModule.FileName;
                        if (string.Equals(exe, pythonw, StringComparison.OrdinalIgnoreCase))
                        {
                            if (!silent)
                                MessageBox.Show("MCTL 正在运行，请先关闭程序再卸载。", "卸载 MCTL",
                                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                            return;
                        }
                    }
                    catch { }
                }
            }
            catch { }

            RemoveShortcuts();
            try { Registry.CurrentUser.DeleteSubKeyTree(RegKey, false); }
            catch { }

            // 复制到临时目录再删除安装目录（自己不能删除正在运行的文件）
            string temp = Path.Combine(Path.GetTempPath(), "mctl_uninst_" + Guid.NewGuid().ToString("N") + ".exe");
            try
            {
                File.Copy(self, temp, true);
                ProcessStartInfo psi = new ProcessStartInfo(temp, "--worker \"" + dir + "\"");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                if (!silent)
                    MessageBox.Show("卸载失败：" + ex.Message, "卸载 MCTL",
                        MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            if (!silent)
                MessageBox.Show("MCTL 已卸载。", "卸载 MCTL",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
        }

        private static void Worker(string dir)
        {
            Thread.Sleep(1200);   // 等待原进程退出、程序文件解锁
            try { Directory.Delete(dir, true); }
            catch (Exception)
            {
                // 目录删不掉时退而求其次：递归删除文件后再删目录
                try
                {
                    foreach (string d in Directory.GetDirectories(dir))
                        TryDeleteDir(d);
                    TryDeleteDir(dir);
                }
                catch { }
            }
            string self = Application.ExecutablePath;
            try
            {
                Process.Start(new ProcessStartInfo("cmd.exe",
                    "/c ping -n 3 127.0.0.1 >nul & del /f /q \"" + self + "\"")
                {
                    UseShellExecute = false,
                    CreateNoWindow = true
                });
            }
            catch { }
        }

        private static void TryDeleteDir(string d)
        {
            try { Directory.Delete(d, true); } catch { }
        }

        private static void RemoveShortcuts()
        {
            try
            {
                string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName);
                if (Directory.Exists(startMenu)) Directory.Delete(startMenu, true);
            }
            catch { }
            try
            {
                string desk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                                           AppName + ".lnk");
                if (File.Exists(desk)) File.Delete(desk);
            }
            catch { }
        }
    }
}
