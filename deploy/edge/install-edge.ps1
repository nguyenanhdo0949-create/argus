<#
.SYNOPSIS
  ARGUS Edge Agent — cài đặt trên máy Windows 10/11 x64 tại điểm thi (GPU DirectX 12 qua DirectML, hoặc CPU).

.DESCRIPTION
  1. Kiểm tra Windows, uv (trình quản lý Python), mô hình
  2. Chép mã Edge vào thư mục cài, tạo môi trường Python 3.12 từ uv.lock (--frozen, không editable)
  3. Chép mô hình từ gói phát hành, kiểm SHA-256 theo manifest (YOLO) và models.lock.json (khuôn mặt, VAD)
  4. Ghi .env.edge (Core, CA máy chủ, thư mục), khóa quyền thư mục dữ liệu (chỉ SYSTEM + Administrators)
  5. Kích hoạt bằng mã một lần lấy từ Console (khóa riêng mTLS sinh tại máy, không rời máy)
  6. argus-edge doctor
  7. Đăng ký tác vụ "\ARGUS\ARGUS Edge Agent": chạy lúc khởi động bằng SYSTEM, tự chạy lại khi lỗi, nhật ký xoay vòng
  Chạy lại để nâng cấp: mã và môi trường được thay, dữ liệu (khóa, chứng chỉ, hàng đợi, bằng chứng) giữ nguyên.

.PARAMETER CoreUrl
  Cổng Edge của Core (ARGUS_EDGE_URL in ra lúc cài máy chủ), vd https://argus.truong.edu.vn:8443

.PARAMETER ActivationCode
  Mã kích hoạt XXXX-XXXX-XXXX (Console → Thiết bị → Edge → Tạo), dùng một lần, hạn 24 giờ. Bỏ trống khi nâng cấp.

.PARAMETER ServerCa
  root CA của máy chủ (argus-root-ca.crt) khi Core dùng CA nội bộ. Bỏ trống nếu Core dùng chứng chỉ công khai.

.EXAMPLE
  .\install-edge.ps1 -CoreUrl https://argus.truong.edu.vn:8443 -ActivationCode ABCD-EFGH-JKLM -ServerCa .\argus-root-ca.crt -Name edge-a101
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$CoreUrl,
    [string]$ActivationCode = "",
    [string]$ServerCa = "",
    [string]$Name = $env:COMPUTERNAME.ToLower(),
    [string]$InstallDir = "C:\ARGUS\edge",
    [string]$ModelsDir = "",
    [string]$Provider = "auto",
    [switch]$SkipTask,
    [switch]$SkipDoctor
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$TaskPath = "\ARGUS\"
$TaskName = "ARGUS Edge Agent"
$Started = Get-Date

function Write-Step([string]$Text) { Write-Host ""; Write-Host "▶ $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "  ✓ $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "  ! $Text" -ForegroundColor Yellow }
function Stop-Install([string]$Text) { Write-Host "✗ $Text" -ForegroundColor Red; exit 1 }
function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { Stop-Install "$([IO.Path]::GetFileName($Exe)) $($Arguments -join ' ') — mã thoát $LASTEXITCODE" }
}
function ConvertTo-EnvPath([string]$Path) { return $Path.Replace("\", "/") }

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not $ModelsDir) { $ModelsDir = Join-Path $repo "models" }
$appDir = Join-Path $InstallDir "app"
$venv = Join-Path $InstallDir "venv"
$dataDir = Join-Path $InstallDir "data"
$modelsOut = Join-Path $InstallDir "models"
$logDir = Join-Path $InstallDir "logs"
$exe = Join-Path $venv "Scripts\argus-edge.exe"

# ── 1. Điều kiện ────────────────────────────────────────────
Write-Step "Kiểm tra điều kiện"
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Install "Cần Windows 64-bit" }
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $SkipTask -and -not $isAdmin) { Stop-Install "Mở PowerShell bằng 'Run as administrator' (cần để đăng ký tác vụ chạy nền và khóa quyền thư mục)" }
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) { Stop-Install "Chưa có uv — cài: winget install --id=astral-sh.uv -e  (rồi mở lại PowerShell)" }
Write-Ok "uv $((& uv --version) -replace '^uv ', '')"
if (-not ($CoreUrl -match '^https://')) { Stop-Install "-CoreUrl phải là https://… (cổng mTLS của Core)" }
if ($ServerCa -and -not (Test-Path $ServerCa)) { Stop-Install "Không thấy $ServerCa" }
foreach ($p in @("apps\edge-agent\pyproject.toml", "apps\edge-agent\uv.lock", "packages\vision-core")) {
    if (-not (Test-Path (Join-Path $repo $p))) { Stop-Install "Thiếu $p trong gói cài ($repo)" }
}
$gpu = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
Write-Ok "GPU: $($gpu -join '; ')"

# ── 2. Mã + môi trường Python ───────────────────────────────
Write-Step "Cài mã Edge và môi trường Python 3.12 ($InstallDir)"
foreach ($d in @($InstallDir, $appDir, $dataDir, $modelsOut, $logDir)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
$copies = @(
    @("apps\edge-agent", "apps\edge-agent"),
    @("packages\contracts", "packages\contracts"),
    @("packages\vision-core", "packages\vision-core"),
    @("packages\audio-core", "packages\audio-core"),
    @("packages\rf-core", "packages\rf-core")
)
foreach ($c in $copies) {
    $src = Join-Path $repo $c[0]; $dst = Join-Path $appDir $c[1]
    # /MIR: bản cài khớp đúng gói phát hành (xóa tệp cũ); bỏ môi trường ảo, bộ đệm, test, dữ liệu
    & robocopy $src $dst /MIR /XD .venv __pycache__ tests .pytest_cache .mypy_cache .ruff_cache var /XF *.pyc .env .env.* /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { Stop-Install "Chép $($c[0]) thất bại (robocopy $LASTEXITCODE)" }
}
$env:UV_PROJECT_ENVIRONMENT = $venv
$env:UV_PYTHON_INSTALL_DIR = Join-Path $InstallDir "python"   # Python riêng của bản cài — SYSTEM luôn đọc được
# only-managed: luôn dùng Python riêng trong thư mục cài, không phụ thuộc Python của người dùng (có thể bị gỡ)
Invoke-Native "uv" @("sync", "--frozen", "--no-dev", "--no-editable", "--python", "3.12", "--python-preference", "only-managed", "--project", (Join-Path $appDir "apps\edge-agent"))
if (-not (Test-Path $exe)) { Stop-Install "Không thấy $exe sau khi cài" }
Write-Ok "Môi trường: $venv"

# ── 3. Mô hình ──────────────────────────────────────────────
Write-Step "Mô hình (kiểm SHA-256)"
$expected = @{}
$lock = Get-Content -Raw -Encoding UTF8 (Join-Path $repo "scripts\models.lock.json") | ConvertFrom-Json
foreach ($prop in $lock.PSObject.Properties) {
    if ($prop.Name -like "models/*") { $expected[$prop.Name.Substring(7)] = $prop.Value }
}
foreach ($sub in @("", "fp16", "int8")) {
    $manifest = Join-Path (Join-Path $ModelsDir $sub) "manifest.json"
    if (-not (Test-Path $manifest)) { continue }
    $m = Get-Content -Raw -Encoding UTF8 $manifest | ConvertFrom-Json
    foreach ($prop in $m.PSObject.Properties) {
        $rel = $prop.Value.file
        if ($sub) { $rel = "$sub/$rel" }
        $expected[$rel] = $prop.Value.sha256
    }
}
$required = @("yolo11n-pose.onnx", "yolo11s-roi320.onnx", "yolo11n.onnx", "face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec.onnx", "face_landmarker.task")
$installed = 0
foreach ($rel in $expected.Keys) {
    $src = Join-Path $ModelsDir $rel
    if (-not (Test-Path $src)) {
        if ($required -contains $rel) { Stop-Install "Thiếu mô hình bắt buộc $rel trong $ModelsDir" }
        continue
    }
    $sha = (Get-FileHash -Algorithm SHA256 $src).Hash.ToLower()
    if ($sha -ne $expected[$rel]) { Stop-Install "$rel sai SHA-256 (tệp bị sửa hoặc tải hỏng) — không cài" }
    $dst = Join-Path $modelsOut $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Copy-Item -Force $src $dst
    $installed++
}
foreach ($sub in @("", "fp16", "int8")) {
    $manifest = Join-Path (Join-Path $ModelsDir $sub) "manifest.json"
    if (Test-Path $manifest) { Copy-Item -Force $manifest (Join-Path (Join-Path $modelsOut $sub) "manifest.json") }
}
Write-Ok "$installed tệp mô hình đúng mã băm → $modelsOut"

# ── 4. Cấu hình + quyền ─────────────────────────────────────
Write-Step "Cấu hình"
$caLine = "ARGUS_EDGE_SERVER_CA_FILE="
if ($ServerCa) {
    $caDst = Join-Path $dataDir "server-ca.crt"
    Copy-Item -Force (Resolve-Path $ServerCa).Path $caDst
    $caLine = "ARGUS_EDGE_SERVER_CA_FILE=$(ConvertTo-EnvPath $caDst)"
}
$envText = @(
    "# ARGUS Edge — sinh bởi install-edge.ps1 lúc $((Get-Date).ToString('yyyy-MM-dd HH:mm'))",
    "ARGUS_EDGE_CORE_URL=$CoreUrl",
    "ARGUS_EDGE_NAME=$Name",
    "ARGUS_EDGE_DATA_DIR=$(ConvertTo-EnvPath $dataDir)",
    "ARGUS_EDGE_MODELS_DIR=$(ConvertTo-EnvPath $modelsOut)",
    "ARGUS_EDGE_PROVIDER=$Provider",
    $caLine
) -join "`n"
$envFile = Join-Path $dataDir ".env.edge"
if (Test-Path $envFile) {
    # Giữ các tùy chỉnh của quản trị (âm thanh, RF, nguồn camera…) — chỉ cập nhật các khóa do bộ cài quản lý
    $managed = @("ARGUS_EDGE_CORE_URL", "ARGUS_EDGE_NAME", "ARGUS_EDGE_DATA_DIR", "ARGUS_EDGE_MODELS_DIR", "ARGUS_EDGE_PROVIDER", "ARGUS_EDGE_SERVER_CA_FILE")
    $keep = @([IO.File]::ReadAllLines($envFile) | Where-Object { $line = $_; -not ($managed | Where-Object { $line.StartsWith("$_=") }) -and -not $line.StartsWith("# ARGUS Edge — sinh") })
    $envText = (@($envText) + $keep) -join "`n"
}
[IO.File]::WriteAllText($envFile, $envText + "`n", $Utf8NoBom)
# Dữ liệu chứa khóa API, khóa riêng mTLS, hàng đợi và bằng chứng: chỉ SYSTEM + Administrators (+ người cài khi không chạy tác vụ)
$grants = @("*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F")
if ($SkipTask) { $grants += "$($env:USERNAME):(OI)(CI)F" }
& icacls $dataDir /inheritance:r /grant:r @grants | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warn "Không khóa được quyền $dataDir (icacls $LASTEXITCODE)" } else { Write-Ok "Quyền thư mục dữ liệu: chỉ SYSTEM + Administrators" }

# ── 5. Kích hoạt ────────────────────────────────────────────
Push-Location $dataDir   # .env.edge được đọc từ thư mục làm việc
try {
    if ($ActivationCode) {
        Write-Step "Kích hoạt với Core ($CoreUrl)"
        Invoke-Native $exe @("activate", $ActivationCode)
    } elseif (-not (Test-Path (Join-Path $dataDir "edge.key"))) {
        Write-Warn "Chưa kích hoạt — chạy lại với -ActivationCode <mã từ Console>"
    } else {
        Write-Ok "Đã kích hoạt trước đó — giữ khóa và chứng chỉ hiện có"
    }
    if (-not $SkipDoctor) {
        Write-Step "Kiểm tra (argus-edge doctor)"
        & $exe doctor
        if ($LASTEXITCODE -ne 0) { Write-Warn "Có mục chưa đạt — xem ở trên" }
    }
} finally { Pop-Location }

# ── 6. Tác vụ chạy nền ──────────────────────────────────────
if ($SkipTask) {
    Write-Warn "Bỏ qua đăng ký tác vụ (-SkipTask). Chạy tay: cd `"$dataDir`"; & `"$exe`" run"
} else {
    Write-Step "Đăng ký tác vụ chạy nền"
    $action = New-ScheduledTaskAction -Execute $exe -Argument "run --log-file `"$(Join-Path $logDir 'edge.log')`"" -WorkingDirectory $dataDir
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $existing = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) { Stop-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue }
    Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Start-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName
    Write-Ok "Tác vụ $TaskPath$TaskName đang chạy — nhật ký: $logDir\edge.log"
}

$elapsed = [int]((Get-Date) - $Started).TotalSeconds
Write-Step "Hoàn tất sau $elapsed giây"
Write-Host "  Trạng thái:  Get-ScheduledTask -TaskPath '$TaskPath' | Get-ScheduledTaskInfo"
Write-Host "  Nhật ký:     Get-Content -Wait '$logDir\edge.log'"
Write-Host "  Gỡ cài đặt:  .\uninstall-edge.ps1 (giữ dữ liệu) — thêm -RemoveData để xóa cả khóa và bằng chứng chưa gửi"
