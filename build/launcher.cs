// MCTL 启动器：用内置 Python 运行时启动 main.py（无控制台窗口，单实例）
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;

namespace MctlLauncher
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            string py = Path.Combine(dir, "python", "pythonw.exe");
            string script = Path.Combine(dir, "main.py");

            if (!File.Exists(py) || !File.Exists(script))
            {
                MessageBox.Show("MCTL 安装不完整：缺少内置 Python 运行时或 main.py。\n请重新运行安装程序。",
                    "MCTL", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            bool created;
            using (Mutex mutex = new Mutex(true, "MCTL_SINGLE_INSTANCE", out created))
            {
                if (!created)
                {
                    MessageBox.Show("MCTL 已经在运行。", "MCTL",
                        MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return;
                }
                ProcessStartInfo psi = new ProcessStartInfo(py, "\"" + script + "\"");
                psi.WorkingDirectory = dir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                try
                {
                    Process p = Process.Start(psi);
                    p.WaitForExit();      // 持有互斥量直到程序退出
                }
                catch (Exception ex)
                {
                    MessageBox.Show("启动失败：" + ex.Message, "MCTL",
                        MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
            }
        }
    }
}
