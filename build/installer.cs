// MCTL 安装程序：单文件（EXE 尾部附带压缩数据），提取内置 Python 运行时 + 模型 + 推理引擎
// 编译：csc /target:winexe /win32icon:app\assets\mctl.ico /r:System.Windows.Forms.dll /r:System.Drawing.dll installer.cs
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace MctlSetup
{
    internal class Entry
    {
        public string Name;
        public int Method;      // 0 = 原样存储, 1 = gzip
        public long Size;       // 解压后大小
        public long Offset;     // 数据在安装包中的偏移
        public long Stored;     // 包中占用字节
    }

    // 只读的子流：把底层文件的一段当成独立流（用于逐个条目解压）
    internal class SubStream : Stream
    {
        private readonly Stream _base;
        private readonly long _start;
        private readonly long _length;
        private long _pos;

        public SubStream(Stream baseStream, long start, long length)
        {
            _base = baseStream;
            _start = start;
            _length = length;
            _base.Seek(_start, SeekOrigin.Begin);
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            long left = _length - _pos;
            if (left <= 0) return 0;
            if (count > left) count = (int)left;
            int n = _base.Read(buffer, offset, count);
            if (n > 0) _pos += n;
            return n;
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return false; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return _length; } }
        public override long Position { get { return _pos; } set { throw new NotSupportedException(); } }
        public override void Flush() { }
        public override long Seek(long offset, SeekOrigin origin) { throw new NotSupportedException(); }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
    }

    internal static class Program
    {
        private const string AppTitle = "MCTL 安装程序";
        private const string AppVersion = "1.0.0";
        private const string RegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\MCTL";
        private const string Magic = "MCTLPK1\n";
        private const int FooterSize = 40;

        private static readonly List<Entry> Entries = new List<Entry>();
        private static long _totalSize;
        private static bool _silent;

        private static Form _form;
        private static TextBox _pathBox;
        private static CheckBox _deskChk;
        private static CheckBox _runChk;
        private static ProgressBar _bar;
        private static Label _status;
        private static Button _installBtn;
        private static Button _browseBtn;
        private static Button _cancelBtn;

        [STAThread]
        private static void Main(string[] args)
        {
            string target = Path.Combine(
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs"),
                "MCTL");
            bool launch = false;
            foreach (string a in args)
            {
                if (a.Equals("/S", StringComparison.OrdinalIgnoreCase)) _silent = true;
                else if (a.Equals("/LAUNCH", StringComparison.OrdinalIgnoreCase)) launch = true;
                else if (a.StartsWith("/D=", StringComparison.OrdinalIgnoreCase)) target = a.Substring(3).Trim('"');
                else if (a.StartsWith("/DIR=", StringComparison.OrdinalIgnoreCase)) target = a.Substring(5).Trim('"');
            }
            Log("start silent=" + _silent + " args=[" + string.Join(" ", args) + "] target=" + target);

            try { LoadIndex(); }
            catch (Exception ex)
            {
                Log("load index failed: " + ex);
                if (_silent) Environment.Exit(3);
                MessageBox.Show("安装包已损坏，无法读取安装数据。\n\n" + ex.Message, AppTitle,
                    MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            Log("index loaded: " + Entries.Count + " files, total=" + _totalSize);

            if (_silent)
            {
                try
                {
                    DoInstall(target, true, launch, null);
                    Log("install done");
                    Environment.Exit(0);
                }
                catch (Exception ex)
                {
                    Log("install failed: " + ex);
                    Environment.Exit(1);
                }
                return;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            BuildUi(target, launch);
            Application.Run(_form);
        }

        private static void Log(string msg)
        {
            try
            {
                File.AppendAllText(Path.Combine(Path.GetTempPath(), "mctl_setup.log"),
                    DateTime.Now.ToString("HH:mm:ss.fff") + "  " + msg + Environment.NewLine,
                    Encoding.UTF8);
            }
            catch { }
        }

        // ------------------------------------------------------------ 安装包
        private static void LoadIndex()
        {
            string exe = Application.ExecutablePath;
            using (FileStream fs = new FileStream(exe, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                long footerPos = FindFooter(fs);
                if (footerPos < 0) throw new Exception("未找到安装数据（magic 不匹配）");
                byte[] footer = new byte[FooterSize];
                fs.Seek(footerPos, SeekOrigin.Begin);
                ReadExact(fs, footer, FooterSize);
                long indexOffset = BitConverter.ToInt64(footer, 8);
                long indexLength = BitConverter.ToInt64(footer, 16);
                _totalSize = BitConverter.ToInt64(footer, 24);
                fs.Seek(indexOffset, SeekOrigin.Begin);
                byte[] buf = new byte[indexLength];
                ReadExact(fs, buf, (int)indexLength);
                string text = Encoding.UTF8.GetString(buf);
                string[] lines = text.Split(new char[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
                if (lines.Length < 2 || lines[0] != "MCTLIDX1") throw new Exception("索引格式不正确");
                Entries.Clear();
                for (int i = 2; i < lines.Length; i++)
                {
                    string[] p = lines[i].Split('\t');
                    if (p.Length < 5) continue;
                    Entry e = new Entry();
                    e.Name = Encoding.UTF8.GetString(Convert.FromBase64String(p[0]));
                    e.Method = int.Parse(p[1]);
                    e.Size = long.Parse(p[2]);
                    e.Offset = long.Parse(p[3]);
                    e.Stored = long.Parse(p[4]);
                    Entries.Add(e);
                }
            }
        }

        // 从文件尾部向前找索引标记：代码签名会在尾部追加证书表，
        // 所以不能假定最后 40 字节就是 footer。
        private static long FindFooter(FileStream fs)
        {
            long len = fs.Length;
            if (len < FooterSize) return -1;
            byte[] magic = Encoding.ASCII.GetBytes(Magic);
            long window = Math.Min(len, 8L * 1024 * 1024);
            byte[] buf = new byte[window];
            fs.Seek(len - window, SeekOrigin.Begin);
            ReadExact(fs, buf, (int)window);
            for (long i = window - FooterSize; i >= 0; i--)
            {
                bool ok = true;
                for (int k = 0; k < 8; k++)
                {
                    if (buf[i + k] != magic[k]) { ok = false; break; }
                }
                if (!ok) continue;
                long idxOff = BitConverter.ToInt64(buf, (int)i + 8);
                long idxLen = BitConverter.ToInt64(buf, (int)i + 16);
                long total = BitConverter.ToInt64(buf, (int)i + 24);
                if (idxOff > 0 && idxLen > 0 && idxOff + idxLen <= len && total > 0)
                    return len - window + i;
            }
            return -1;
        }

        private static void DoInstall(string target, bool desktopShortcut, bool launch, Action<int, string> progress)
        {
            if (string.IsNullOrEmpty(target)) throw new Exception("安装路径为空");
            target = Path.GetFullPath(target);

            // 磁盘空间检查（解压后大小 + 100MB 余量）
            try
            {
                string root = Path.GetPathRoot(target);
                DriveInfo di = new DriveInfo(root);
                long need = _totalSize + 100L * 1024 * 1024;
                if (di.AvailableFreeSpace < need)
                    throw new Exception("磁盘空间不足：需要约 " + FormatSize(need) +
                                        "，可用 " + FormatSize(di.AvailableFreeSpace));
            }
            catch (Exception ex)
            {
                if (ex.Message.StartsWith("磁盘空间不足")) throw;
            }

            Directory.CreateDirectory(target);
            Log("target dir ready: " + target);
            foreach (string sub in new string[] { "output", "data", "models", "runtime" })
            {
                try { Directory.CreateDirectory(Path.Combine(target, sub)); }
                catch { }
            }
            long done = 0;
            int lastPct = -1;
            int count = 0;

            using (FileStream fs = new FileStream(Application.ExecutablePath, FileMode.Open,
                                                  FileAccess.Read, FileShare.Read))
            {
                foreach (Entry e in Entries)
                {
                    string dest = Path.Combine(target, e.Name.Replace('/', '\\'));
                    string dir = Path.GetDirectoryName(dest);
                    if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

                    fs.Seek(e.Offset, SeekOrigin.Begin);
                    using (FileStream outFs = new FileStream(dest, FileMode.Create,
                                             FileAccess.Write, FileShare.None, 1024 * 1024))
                    {
                        if (e.Method == 1)
                        {
                            using (SubStream sub = new SubStream(fs, e.Offset, e.Stored))
                            using (GZipStream gz = new GZipStream(sub, CompressionMode.Decompress))
                                CopyBoth(gz, outFs, 0, false, ref done, progress);
                        }
                        else
                        {
                            CopyBoth(fs, outFs, e.Stored, true, ref done, progress);
                        }
                    }

                    int pct = _totalSize > 0 ? (int)(done * 100 / _totalSize) : 0;
                    if (pct != lastPct)
                    {
                        lastPct = pct;
                        if (progress != null) progress(pct, e.Name);
                    }
                    count++;
                    if (count % 200 == 0) Log("extracted " + count + " files, " + pct + "%");
                }
            }

            Log("extract finished");
            if (progress != null) progress(100, "创建快捷方式…");
            CreateShortcuts(target, desktopShortcut);
            WriteRegistry(target);
            WriteInstallInfo(target);
            Log("shortcuts/registry done");

            if (launch)
            {
                try { Process.Start(Path.Combine(target, "MCTL.exe")); }
                catch { }
            }
        }

        private static void CopyBoth(Stream src, Stream dst, long exact, bool bounded,
                                     ref long done, Action<int, string> progress)
        {
            byte[] buf = new byte[256 * 1024];
            long read = 0;
            long lastReport = 0;
            while (true)
            {
                int want = buf.Length;
                if (bounded)
                {
                    long left = exact - read;
                    if (left <= 0) break;
                    if (want > left) want = (int)left;
                }
                int n = src.Read(buf, 0, want);
                if (n <= 0) break;
                dst.Write(buf, 0, n);
                read += n;
                done += n;
                if (progress != null && done - lastReport > 8L * 1024 * 1024)
                {
                    lastReport = done;
                    int pct = _totalSize > 0 ? (int)(done * 100 / _totalSize) : 0;
                    progress(pct, "");
                }
            }
        }

        private static void CreateShortcuts(string target, bool desktop)
        {
            string appExe = Path.Combine(target, "MCTL.exe");
            string unExe = Path.Combine(target, "uninstall.exe");
            string icon = Path.Combine(target, "app\\assets\\mctl.ico");
            string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
            string startDir = Path.Combine(programs, "MCTL");
            try
            {
                Directory.CreateDirectory(startDir);
                MakeLink(Path.Combine(startDir, "MCTL.lnk"), appExe, "", target, icon, "MCTL 汉化工具");
                MakeLink(Path.Combine(startDir, "卸载 MCTL.lnk"), unExe, "", target, icon, "卸载 MCTL");
            }
            catch { }
            if (desktop)
            {
                try
                {
                    string desk = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "MCTL.lnk");
                    MakeLink(desk, appExe, "", target, icon, "MCTL 汉化工具");
                }
                catch { }
            }
        }

        private static void MakeLink(string lnkPath, string targetExe, string arguments,
                                     string workDir, string icon, string desc)
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) return;
            object shell = Activator.CreateInstance(shellType);
            object lnk = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell,
                                                new object[] { lnkPath });
            Type lt = lnk.GetType();
            lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { targetExe });
            lt.InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { arguments });
            lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { workDir });
            lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { icon + ",0" });
            lt.InvokeMember("Description", BindingFlags.SetProperty, null, lnk, new object[] { desc });
            lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
        }

        private static void WriteRegistry(string target)
        {
            try
            {
                using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RegKey))
                {
                    k.SetValue("DisplayName", "MCTL " + AppVersion);
                    k.SetValue("DisplayVersion", AppVersion);
                    k.SetValue("Publisher", "GorDen");
                    k.SetValue("InstallLocation", target);
                    k.SetValue("DisplayIcon", Path.Combine(target, "app\\assets\\mctl.ico"));
                    k.SetValue("UninstallString", "\"" + Path.Combine(target, "uninstall.exe") + "\"");
                    k.SetValue("QuietUninstallString", "\"" + Path.Combine(target, "uninstall.exe") + "\" /S");
                    k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    k.SetValue("EstimatedSize", (int)Math.Min(_totalSize / 1024, int.MaxValue),
                               RegistryValueKind.DWord);
                }
            }
            catch { }
        }

        private static void WriteInstallInfo(string target)
        {
            try
            {
                string[] lines = new string[]
                {
                    "MCTL " + AppVersion,
                    "安装位置: " + target,
                    "安装时间: " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"),
                    "卸载方式: 控制面板 → 程序和功能 → MCTL，或运行 uninstall.exe"
                };
                File.WriteAllLines(Path.Combine(target, "install_info.txt"), lines, Encoding.UTF8);
            }
            catch { }
        }

        // ------------------------------------------------------------ 界面
        private static void BuildUi(string target, bool launch)
        {
            _form = new Form();
            _form.Text = AppTitle;
            _form.ClientSize = new Size(600, 420);
            _form.FormBorderStyle = FormBorderStyle.FixedDialog;
            _form.MaximizeBox = false;
            _form.MinimizeBox = false;
            _form.StartPosition = FormStartPosition.CenterScreen;
            _form.BackColor = Color.White;
            _form.Font = new Font("Microsoft YaHei UI", 9F);

            try { _form.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); }
            catch { }

            Label title = new Label();
            title.Text = "MCTL  本地离线 Minecraft 汉化工具";
            title.Font = new Font("Microsoft YaHei UI", 15F, FontStyle.Bold);
            title.ForeColor = Color.FromArgb(43, 53, 67);
            title.AutoSize = true;
            title.Location = new Point(28, 24);
            _form.Controls.Add(title);

            Label sub = new Label();
            sub.Text = "内置腾讯混元 Hy-MT3 模型与推理引擎，安装后即可离线使用（无需 Python 环境）。";
            sub.ForeColor = Color.FromArgb(110, 120, 134);
            sub.AutoSize = true;
            sub.Location = new Point(30, 62);
            _form.Controls.Add(sub);

            Label sizeLbl = new Label();
            sizeLbl.Text = "需要磁盘空间：" + FormatSize(_totalSize) + "   ·   版本 " + AppVersion;
            sizeLbl.ForeColor = Color.FromArgb(110, 120, 134);
            sizeLbl.AutoSize = true;
            sizeLbl.Location = new Point(30, 86);
            _form.Controls.Add(sizeLbl);

            Label destLbl = new Label();
            destLbl.Text = "安装位置";
            destLbl.ForeColor = Color.FromArgb(43, 53, 67);
            destLbl.AutoSize = true;
            destLbl.Location = new Point(30, 126);
            _form.Controls.Add(destLbl);

            _pathBox = new TextBox();
            _pathBox.Text = target;
            _pathBox.Location = new Point(30, 148);
            _pathBox.Width = 446;
            _pathBox.Select(0, 0);
            _form.Controls.Add(_pathBox);

            _browseBtn = new Button();
            _browseBtn.Text = "浏览…";
            _browseBtn.Location = new Point(484, 146);
            _browseBtn.Width = 84;
            _browseBtn.Height = 26;
            _browseBtn.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog())
                {
                    d.Description = "选择 MCTL 安装位置";
                    if (Directory.Exists(_pathBox.Text)) d.SelectedPath = _pathBox.Text;
                    if (d.ShowDialog(_form) == DialogResult.OK) _pathBox.Text = d.SelectedPath;
                }
            };
            _form.Controls.Add(_browseBtn);

            _deskChk = new CheckBox();
            _deskChk.Text = "创建桌面快捷方式";
            _deskChk.Checked = true;
            _deskChk.AutoSize = true;
            _deskChk.Location = new Point(30, 190);
            _form.Controls.Add(_deskChk);

            _runChk = new CheckBox();
            _runChk.Text = "安装完成后启动 MCTL";
            _runChk.Checked = launch;
            _runChk.AutoSize = true;
            _runChk.Location = new Point(30, 216);
            _form.Controls.Add(_runChk);

            _bar = new ProgressBar();
            _bar.Location = new Point(30, 262);
            _bar.Width = 538;
            _bar.Height = 14;
            _form.Controls.Add(_bar);

            _status = new Label();
            _status.Text = "准备安装";
            _status.ForeColor = Color.FromArgb(110, 120, 134);
            _status.AutoSize = true;
            _status.Location = new Point(30, 284);
            _form.Controls.Add(_status);

            _installBtn = new Button();
            _installBtn.Text = "开始安装";
            _installBtn.Location = new Point(378, 340);
            _installBtn.Width = 92;
            _installBtn.Height = 30;
            _installBtn.Click += delegate { StartInstall(); };
            _form.Controls.Add(_installBtn);

            _cancelBtn = new Button();
            _cancelBtn.Text = "取消";
            _cancelBtn.Location = new Point(478, 340);
            _cancelBtn.Width = 92;
            _cancelBtn.Height = 30;
            _cancelBtn.Click += delegate { _form.Close(); };
            _form.Controls.Add(_cancelBtn);

            _form.FormClosing += delegate(object s, FormClosingEventArgs e)
            {
                if (_installBtn.Enabled == false && e.CloseReason == CloseReason.UserClosing)
                {
                    e.Cancel = true;
                    _status.Text = "正在安装，请稍候…";
                }
            };
        }

        private static void StartInstall()
        {
            string target = _pathBox.Text.Trim();
            if (target.Length == 0)
            {
                MessageBox.Show("请填写安装位置。", AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            try { target = Path.GetFullPath(target); }
            catch (Exception ex)
            {
                MessageBox.Show("安装路径不合法：" + ex.Message, AppTitle,
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            bool desktop = _deskChk.Checked;
            bool launch = _runChk.Checked;
            _pathBox.Enabled = false;
            _browseBtn.Enabled = false;
            _deskChk.Enabled = false;
            _runChk.Enabled = false;
            _installBtn.Enabled = false;
            _cancelBtn.Enabled = false;
            _installBtn.Text = "安装中…";

            Thread t = new Thread(delegate()
            {
                try
                {
                    DoInstall(target, desktop, launch, delegate(int pct, string name)
                    {
                        try
                        {
                            _form.BeginInvoke(new Action(delegate
                            {
                                if (pct < 0) pct = 0;
                                if (pct > 100) pct = 100;
                                _bar.Value = pct;
                                _status.Text = name.Length > 0
                                    ? "正在安装：" + name
                                    : "正在安装：" + pct + "%";
                            }));
                        }
                        catch { }
                    });
                    _form.BeginInvoke(new Action(delegate
                    {
                        _bar.Value = 100;
                        _status.Text = "安装完成";
                        MessageBox.Show("MCTL 安装完成！\n\n安装位置：" + target +
                                        "\n\n可以从开始菜单或桌面快捷方式启动。",
                            AppTitle, MessageBoxButtons.OK, MessageBoxIcon.Information);
                        _form.Close();
                    }));
                }
                catch (Exception ex)
                {
                    string msg = ex.Message;
                    _form.BeginInvoke(new Action(delegate
                    {
                        _status.Text = "安装失败";
                        MessageBox.Show("安装失败：" + msg, AppTitle,
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
                        _pathBox.Enabled = true;
                        _browseBtn.Enabled = true;
                        _deskChk.Enabled = true;
                        _runChk.Enabled = true;
                        _installBtn.Enabled = true;
                        _cancelBtn.Enabled = true;
                        _installBtn.Text = "重新安装";
                    }));
                }
            });
            t.IsBackground = true;
            t.Start();
        }

        private static void ReadExact(Stream s, byte[] buf, int count)
        {
            int off = 0;
            while (off < count)
            {
                int n = s.Read(buf, off, count - off);
                if (n <= 0) throw new EndOfStreamException();
                off += n;
            }
        }

        private static string FormatSize(long bytes)
        {
            double mb = bytes / 1048576.0;
            if (mb >= 1024) return (mb / 1024.0).ToString("0.0") + " GB";
            return mb.ToString("0") + " MB";
        }
    }
}
