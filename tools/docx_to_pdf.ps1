# Export a Word document to PDF through the installed Microsoft Word (COM).
# Needs nothing but Windows + MS Word: no Python packages, no LibreOffice.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File docx_to_pdf.ps1 -In <file.docx> -Out <file.pdf>
#
# The document is opened read-only, macros are disabled for the whole
# automation instance, nothing is added to the recent-files list and Word is
# closed afterwards. Keep this file ASCII-only: Windows PowerShell 5.1 reads
# BOM-less scripts in the ANSI code page.
param(
    [string]$In = "",
    [string]$Out = ""
)

$ErrorActionPreference = "Stop"

if ($In -eq "" -or $Out -eq "") {
    Write-Error "usage: -In <file.docx> -Out <file.pdf>"
    exit 2
}
$In = [System.IO.Path]::GetFullPath($In)
$Out = [System.IO.Path]::GetFullPath($Out)

if (-not (Test-Path -LiteralPath $In -PathType Leaf)) {
    Write-Error "input not found: $In"
    exit 2
}
$ext = [System.IO.Path]::GetExtension($In).ToLowerInvariant()
if ($ext -eq ".docm") {
    Write-Error "macro-enabled documents are refused: save a .docx copy first"
    exit 3
}
$outDir = [System.IO.Path]::GetDirectoryName($Out)
if (-not (Test-Path -LiteralPath $outDir)) {
    New-Item -ItemType Directory -Path $outDir | Out-Null
}

$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0        # wdAlertsNone
    $word.AutomationSecurity = 3   # msoAutomationSecurityForceDisable: macros never run
    # Documents.Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles)
    $doc = $word.Documents.Open($In, $false, $true, $false)
    $pages = $doc.ComputeStatistics(2)   # wdStatisticPages, forces pagination
    $doc.ExportAsFixedFormat($Out, 17)   # wdExportFormatPDF
    Write-Output ("pages={0}" -f $pages)
}
finally {
    if ($doc -ne $null) {
        $doc.Close(0)   # wdDoNotSaveChanges
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
    }
    if ($word -ne $null) {
        $word.Quit()
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word)
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
