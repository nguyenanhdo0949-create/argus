<#
.SYNOPSIS
  Gỡ ARGUS Edge Agent khỏi máy Windows. Mặc định GIỮ dữ liệu (khóa API, chứng chỉ mTLS, hàng đợi sự kiện, bằng chứng
  chưa gửi) để cài lại không cần kích hoạt lại. -RemoveData xóa cả dữ liệu — sự kiện/bằng chứng chưa gửi lên Core sẽ mất.
.EXAMPLE
  .\uninstall-edge.ps1
.EXAMPLE
  .\uninstall-edge.ps1 -RemoveData
#>
[CmdletBinding()]
param(
    [string]$InstallDir = "C:\ARGUS\edge",
    [switch]$RemoveData,
    [switch]$Force
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$TaskPath = "\ARGUS\"
$TaskName = "ARGUS Edge Agent"

$task = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Confirm:$false
    Write-Host "✓ Đã gỡ tác vụ $TaskPath$TaskName"
}
foreach ($d in @("app", "venv", "python", "models", "logs")) {
    $p = Join-Path $InstallDir $d
    if (Test-Path $p) { Remove-Item -Recurse -Force $p; Write-Host "✓ Đã xóa $p" }
}
$data = Join-Path $InstallDir "data"
if ($RemoveData -and (Test-Path $data)) {
    $db = Join-Path $data "edge.db"
    Write-Host "! Thư mục dữ liệu chứa khóa của Edge và hàng đợi sự kiện/bằng chứng CHƯA GỬI lên Core: $data" -ForegroundColor Yellow
    if (-not $Force) {
        $answer = Read-Host "Gõ XOA để xóa vĩnh viễn (không hoàn tác được)"
        if ($answer -ne "XOA") { Write-Host "Giữ nguyên dữ liệu."; exit 0 }
    }
    Remove-Item -Recurse -Force $data
    Write-Host "✓ Đã xóa dữ liệu — thu hồi Edge này trên Console (Thiết bị → Edge → Thu hồi)"
} elseif (Test-Path $data) {
    Write-Host "  Giữ dữ liệu tại $data (cài lại sẽ dùng tiếp khóa và chứng chỉ)"
}
