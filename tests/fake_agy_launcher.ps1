param([string]$Executable, [string]$Python, [string]$Fixture)
$ErrorActionPreference = 'Stop'
# The executable relays argv as UTF-8 base64, avoiding Windows quoting ambiguities.
$Source = @'
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
public static class FixtureLauncher {
    public static int Main(string[] args) {
        string[] config = File.ReadAllLines(typeof(FixtureLauncher).Assembly.Location + ".txt", Encoding.UTF8);
        var encoded = Array.ConvertAll(args, x => Convert.ToBase64String(Encoding.UTF8.GetBytes(x)));
        var start = new ProcessStartInfo(config[0], "\"" + config[1] + "\" --base64 " + String.Join(" ", encoded));
        start.UseShellExecute = false;
        using (var child = Process.Start(start)) { child.WaitForExit(); return child.ExitCode; }
    }
}
'@
Add-Type -TypeDefinition $Source -OutputAssembly $Executable -OutputType ConsoleApplication
[IO.File]::WriteAllLines("$Executable.txt", @($Python, $Fixture), (New-Object Text.UTF8Encoding($false)))