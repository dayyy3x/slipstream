# Compiles the overlay with the C# compiler built into Windows. Nothing is downloaded.
$ErrorActionPreference = 'Stop'
$fx = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$out = Join-Path $PSScriptRoot '..\bin'
$assets = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\assets')).Path
New-Item -ItemType Directory -Force $out | Out-Null
# A copy that is running keeps working: its file is moved aside, and removed by a later build.
foreach ($exe in "$out\SkydiveUi.exe", "$assets\..\Slipstream.exe") {
    Get-Item "$exe.*.old" -ErrorAction SilentlyContinue | Remove-Item -ErrorAction SilentlyContinue
    if (Test-Path $exe) { Move-Item $exe "$exe.$(Get-Random).old" }
    Get-Item "$exe.*.old" -ErrorAction SilentlyContinue | Remove-Item -ErrorAction SilentlyContinue
}
$global:LASTEXITCODE = 0
$refs = 'WPF\PresentationCore.dll','WPF\PresentationFramework.dll','WPF\WindowsBase.dll','WPF\UIAutomationClient.dll',
        'WPF\UIAutomationTypes.dll','WPF\System.Speech.dll','System.Xaml.dll','System.Web.Extensions.dll','System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll' |
        ForEach-Object { "/r:$(Join-Path $fx $_)" }
# Windows' own descriptions of its composition engine, used for the blurred bar.
$refs += 'System.Runtime.dll','System.Runtime.InteropServices.WindowsRuntime.dll','System.Runtime.WindowsRuntime.dll','System.Numerics.dll','System.Numerics.Vectors.dll' |
        ForEach-Object { Join-Path $fx $_ } | Where-Object { Test-Path $_ } | ForEach-Object { "/r:$_" }
$refs += 'Windows.Foundation.winmd','Windows.UI.winmd','Windows.System.winmd' | ForEach-Object { "/r:$env:WINDIR\System32\WinMetadata\$_" }
& "$fx\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /warn:4 "/win32manifest:$PSScriptRoot\app.manifest" `
    "/win32icon:$assets\slipstream.ico" "/resource:$assets\design-claude\tokens.json,tokens-claude.json" "/resource:$assets\slipstream.ico,logo-claude.ico" "/resource:$assets\snap.png,snap.png" "/out:$out\SkydiveUi.exe" $refs (Get-ChildItem $PSScriptRoot -Filter *.cs).FullName `
    (Get-ChildItem "$assets\sounds" -Recurse -Filter *.wav | ForEach-Object { "/resource:$($_.FullName),sound-$($_.Directory.Name)-$($_.Name)" })
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& "$fx\csc.exe" /nologo /target:winexe /optimize+ /codepage:65001 /warn:4 "/win32icon:$assets\slipstream.ico" /r:System.Windows.Forms.dll `
    "/out:$assets\..\Slipstream.exe" "$assets\..\packaging\launcher\Launcher.cs"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item "$PSScriptRoot\SkydiveUi.exe.config" $out -Force
"Built $((Resolve-Path "$out\SkydiveUi.exe").Path)"
