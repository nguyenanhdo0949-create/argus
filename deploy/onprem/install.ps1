<#
.SYNOPSIS
  ARGUS on-prem — trình cài đặt cho máy chủ Windows (Docker Desktop hoặc Docker Engine ≥ 25 với Compose ≥ 2.24).

.DESCRIPTION
  Các bước: kiểm tra điều kiện → chuẩn bị image (build / pull / load) → sinh .env (MỘT lần) → mô hình khuôn mặt →
  khởi động stack → quản trị viên đầu tiên → kiểm tra → xuất root CA cho máy giám thị và Edge.
  Chạy lại an toàn: .env đã có không bao giờ bị ghi đè (ghi đè = đổi KEK = mất dữ liệu đã mã hóa).
  Tài liệu: docs/install/onprem.md

.EXAMPLE
  .\install.ps1
  Hỏi từng bước.

.EXAMPLE
  .\install.ps1 -Domain argus.truong.edu.vn -OrgCode THPT-ND -OrgName "Trường THPT Nguyễn Du" -Yes
  Chạy không hỏi (tự động hóa).
#>
[CmdletBinding()]
param(
    [string]$Domain = "",
    [string]$Tls = "internal",
    [string[]]$LanIp = @(),
    [string]$OrgCode = "",
    [string]$OrgName = "",
    [string]$Admin = "admin",
    [string]$AdminName = "Quản trị hệ thống",
    [string]$Images = "auto",
    [string]$ImagePrefix = "localhost/argus",
    [string]$Version = "2.0.0",
    [string]$Models = "download",
    [int]$HttpPort = 80,
    [int]$HttpsPort = 443,
    [int]$EdgePort = 8443,
    [int]$S3Port = 9443,
    [int]$RtspPort = 8554,
    [int]$WebrtcUdpPort = 8189,
    [string]$Subnet = "172.31.250.0/24",
    [int]$ApiWorkers = 4,
    [string]$Project = "argus",
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
# Đầu ra của docker (UTF-8) và chữ tiếng Việt trên console
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$Started = Get-Date
Push-Location $PSScriptRoot

function Write-Step([string]$Text) { Write-Host ""; Write-Host "▶ $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "  ✓ $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "  ! $Text" -ForegroundColor Yellow }
function Stop-Install([string]$Text) { Write-Host "✗ $Text" -ForegroundColor Red; Pop-Location; exit 1 }

function Invoke-Native {
    # Chạy lệnh ngoài, dừng nếu mã thoát khác 0 (PowerShell 5.1 không tự dừng với lệnh ngoài)
    param([string]$Exe, [string[]]$Arguments, [switch]$Capture, [switch]$AllowFail)
    if ($Capture) { $out = & $Exe @Arguments } else { & $Exe @Arguments }
    if ($LASTEXITCODE -ne 0 -and -not $AllowFail) { Stop-Install "$Exe $($Arguments -join ' ') — mã thoát $LASTEXITCODE" }
    if ($Capture) { return $out }
}

function Invoke-Quiet {
    # Chạy lệnh ngoài, bỏ mọi đầu ra; $true nếu mã thoát 0. PowerShell 5.1: chuyển hướng stderr của lệnh ngoài
    # khi ErrorActionPreference=Stop biến dòng stderr đầu tiên thành lỗi dừng — tạm đặt Continue.
    param([string]$Exe, [string[]]$Arguments)
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Exe @Arguments *> $null } finally { $ErrorActionPreference = $old }
    return ($LASTEXITCODE -eq 0)
}

function Read-Value([string]$Prompt, [string]$Current, [string]$Default) {
    if ($Current) { $Default = $Current }
    if ($Yes) { return $Default }
    $suffix = ""
    if ($Default) { $suffix = " [$Default]" }
    $answer = Read-Host "  $Prompt$suffix"
    if ($answer) { return $answer }
    return $Default
}

function Get-EnvValue([string]$Key) {
    foreach ($line in [IO.File]::ReadAllLines((Join-Path $PSScriptRoot ".env"))) {
        if ($line.StartsWith("$Key=")) { return $line.Substring($Key.Length + 1).Trim('"') }
    }
    return ""
}

# ── 1. Điều kiện ────────────────────────────────────────────
Write-Step "Kiểm tra điều kiện"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Stop-Install "Chưa cài Docker Desktop — https://docs.docker.com/desktop/setup/install/windows-install/" }
$engine = & docker version --format "{{.Server.Version}}"
if ($LASTEXITCODE -ne 0 -or -not $engine) { Stop-Install "Docker chưa chạy — mở Docker Desktop rồi chạy lại" }
if ([int]($engine.Split(".")[0]) -lt 25) { Stop-Install "Cần Docker Engine ≥ 25 (đang có $engine)" }
$cv = (& docker compose version --short).TrimStart("v")
$cvParts = $cv.Split(".")
if ([int]$cvParts[0] -lt 2 -or ([int]$cvParts[0] -eq 2 -and [int]$cvParts[1] -lt 24)) { Stop-Install "Cần Docker Compose ≥ 2.24 (đang có $cv)" }
Write-Ok "Docker Engine $engine, Compose $cv"
$memGb = [math]::Floor([double](& docker info --format "{{.MemTotal}}") / 1GB)
if ($memGb -lt 4) { Stop-Install "Docker chỉ được cấp $memGb GB RAM — cần tối thiểu 4 GB (khuyến nghị 8 GB; chỉnh trong Docker Desktop → Settings → Resources)" }
if ($memGb -lt 8) { Write-Warn "Docker được cấp $memGb GB RAM — khuyến nghị ≥ 8 GB cho kỳ thi nhiều phòng" } else { Write-Ok "RAM cho Docker: $memGb GB" }

$firstInstall = -not (Test-Path (Join-Path $PSScriptRoot ".env"))
if ($firstInstall) {
    foreach ($p in @($HttpPort, $HttpsPort, $EdgePort, $S3Port, $RtspPort)) {
        if (Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) {
            Write-Warn "Cổng TCP $p đang bị chiếm — giải phóng hoặc đổi bằng -HttpPort/-HttpsPort/-EdgePort/-S3Port/-RtspPort"
        }
    }
}

# ── 2. Thông tin bản cài ────────────────────────────────────
if ($firstInstall) {
    Write-Step "Thông tin bản cài"
    try { $guess = [System.Net.Dns]::GetHostEntry([string]$env:COMPUTERNAME).HostName.ToLower() } catch { $guess = $env:COMPUTERNAME.ToLower() }
    $Domain = Read-Value "Tên miền hoặc IP để truy cập ARGUS" $Domain $guess
    if (-not $Domain) { Stop-Install "Thiếu -Domain" }
    $Tls = Read-Value "Chứng chỉ TLS (internal | email ACME | `"/certs/cert.pem /certs/key.pem`")" $Tls "internal"
    if ($LanIp.Count -eq 0) {
        # IPv4 của card mạng thật (bỏ cầu nối Hyper-V/WSL/Docker, VPN, địa chỉ tự cấp)
        $LanIp = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue |
            Where-Object { $_.InterfaceAlias -notmatch "vEthernet|WSL|Loopback|Docker|VirtualBox|VMware|Tailscale|ZeroTier|Bluetooth" -and
                $_.IPAddress -notlike "169.254.*" -and $_.IPAddress -ne "127.0.0.1" } |
            Select-Object -First 3 -ExpandProperty IPAddress)
    }
    $lanText = "(không có — chỉ dùng tên miền)"
    if ($LanIp.Count -gt 0) { $lanText = $LanIp -join ", " }
    Write-Ok "IP LAN quảng bá cho WebRTC: $lanText"
} else {
    Write-Step "Đã có .env — giữ nguyên cấu hình và khóa của bản cài này"
    $Version = Get-EnvValue "ARGUS_VERSION"; $ImagePrefix = Get-EnvValue "ARGUS_IMAGE_PREFIX"
    $Domain = Get-EnvValue "ARGUS_DOMAIN"; $Tls = Get-EnvValue "ARGUS_TLS"
    Write-Ok "ARGUS $Version · $Domain"
}
$apiImg = "$ImagePrefix/api:$Version"
$webImg = "$ImagePrefix/web:$Version"

# ── 3. Image ────────────────────────────────────────────────
Write-Step "Chuẩn bị image ($Images)"
if ($Images -eq "auto") {
    $hasApi = Invoke-Quiet docker @("image", "inspect", $apiImg)
    $hasWeb = Invoke-Quiet docker @("image", "inspect", $webImg)
    if ($hasApi -and $hasWeb) { $Images = "present" }
    elseif (Test-Path (Join-Path $PSScriptRoot "..\..\apps\api\Dockerfile")) { $Images = "build" }
    else { $Images = "pull" }
}
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
switch -Wildcard ($Images) {
    "present" { Write-Ok "Đã có $apiImg và $webImg" }
    "build" {
        Invoke-Native docker @("build", "-f", (Join-Path $repo "apps\api\Dockerfile"), "--build-arg", "VERSION=$Version", "-t", $apiImg, $repo)
        Invoke-Native docker @("build", "--build-arg", "VERSION=$Version", "--build-arg", "ARGUS_CORE_URL=http://api:8000", "-t", $webImg, (Join-Path $repo "apps\web"))
        Write-Ok "Đã build từ mã nguồn"
    }
    "pull" { Invoke-Native docker @("pull", $apiImg); Invoke-Native docker @("pull", $webImg); Write-Ok "Đã tải từ registry" }
    "load:*" {
        $file = $Images.Substring(5)
        if (-not (Test-Path $file)) { Stop-Install "Không thấy $file" }
        Invoke-Native docker @("load", "-i", $file); Write-Ok "Đã nạp gói offline $file"
    }
    default { Stop-Install "-Images không hợp lệ: $Images" }
}

# ── 4. .env (một lần) ───────────────────────────────────────
if ($firstInstall) {
    Write-Step "Sinh cấu hình và khóa (.env)"
    $envArgs = @("run", "--rm", $apiImg, "setup", "env", "--domain", $Domain, "--tls", $Tls, "--version", $Version,
        "--image-prefix", $ImagePrefix, "--http-port", "$HttpPort", "--https-port", "$HttpsPort", "--edge-port", "$EdgePort",
        "--s3-port", "$S3Port", "--rtsp-port", "$RtspPort", "--webrtc-udp-port", "$WebrtcUdpPort", "--subnet", $Subnet,
        "--api-workers", "$ApiWorkers", "--project", $Project)
    foreach ($ip in $LanIp) { $envArgs += @("--lan-host", $ip) }
    $envLines = Invoke-Native docker $envArgs -Capture
    $envPath = Join-Path $PSScriptRoot ".env"
    # LF, UTF-8 không BOM: dấu xuống dòng CRLF sẽ lọt "\r" vào mật khẩu khi compose đọc tệp
    [IO.File]::WriteAllText($envPath, (($envLines -join "`n") + "`n"), $Utf8NoBom)
    # Chỉ người cài, Administrators và SYSTEM đọc được (SID — không phụ thuộc ngôn ngữ Windows)
    & icacls $envPath /inheritance:r /grant:r "$($env:USERNAME):F" "*S-1-5-32-544:F" "*S-1-5-18:F" | Out-Null
    Write-Ok ".env (chỉ quản trị đọc được) — SAO LƯU tệp này tách biệt khỏi dữ liệu: mất KEK = mất dữ liệu mã hóa"
}
# Image hạ tầng (PostgreSQL, Valkey, NATS, SeaweedFS, MediaMTX, Caddy) ghim theo digest trong compose.yml
Invoke-Native docker @("compose", "pull", "--quiet", "--ignore-buildable", "--policy", "missing")

# ── 5. Mô hình khuôn mặt ────────────────────────────────────
Write-Step "Mô hình khuôn mặt (xác minh danh tính, làm mờ khi xuất bằng chứng)"
if ($Models -eq "skip") {
    Write-Warn "Bỏ qua — chạy sau: docker compose run --rm --no-deps setup setup models"
} elseif ($Models -eq "download") {
    Invoke-Native docker @("compose", "run", "--rm", "--no-deps", "-T", "setup", "setup", "models")
} else {
    if (-not (Test-Path $Models -PathType Container)) { Stop-Install "Không thấy thư mục $Models" }
    $src = (Resolve-Path $Models).Path
    Invoke-Native docker @("compose", "run", "--rm", "--no-deps", "-T", "-v", "${src}:/import:ro", "setup", "setup", "models", "--from", "/import")
}

# ── 6. Khởi động ────────────────────────────────────────────
Write-Step "Khởi động stack (lần đầu: khởi tạo CSDL, migration, CA của Edge)"
& docker compose up -d --wait --wait-timeout 600
if ($LASTEXITCODE -ne 0) {
    & docker compose ps
    & docker compose logs --tail 40 setup api
    Stop-Install "Stack chưa sẵn sàng"
}
Write-Ok "Mọi dịch vụ đã chạy"

# ── 7. Quản trị viên đầu tiên ───────────────────────────────
Write-Step "Quản trị viên đầu tiên"
if ($OrgCode -or -not $Yes) {
    $OrgCode = Read-Value "Mã tổ chức (IN HOA, vd THPT-NGUYEN-DU)" $OrgCode ""
    $OrgName = Read-Value "Tên tổ chức" $OrgName ""
    $Admin = Read-Value "Tên đăng nhập quản trị" $Admin "admin"
    if ($OrgCode -and $OrgName) {
        & docker compose exec -T api argus setup admin --org-code $OrgCode --org-name $OrgName --username $Admin --full-name $AdminName
        if ($LASTEXITCODE -ne 0) { Write-Warn "Không tạo được (đã có tài khoản này?) — khôi phục: docker compose exec api argus setup admin --help" }
    } else {
        Write-Warn "Bỏ qua — tạo sau: docker compose exec api argus setup admin --org-code … --org-name …"
    }
}

# ── 8. Kiểm tra ─────────────────────────────────────────────
Write-Step "Kiểm tra sau cài đặt"
& docker compose exec -T api argus setup check
if ($LASTEXITCODE -ne 0) { Write-Warn "Có mục chưa đạt — xem chi tiết ở trên" }

# ── 9. Root CA ──────────────────────────────────────────────
if ($Tls -eq "internal") {
    Write-Step "Root CA nội bộ (cài vào máy giám thị/kiosk và cấu hình cho Edge)"
    $ca = Join-Path $PSScriptRoot "argus-root-ca.crt"
    for ($i = 0; $i -lt 30 -and -not (Test-Path $ca); $i++) {
        if (-not (Invoke-Quiet docker @("compose", "cp", "caddy:/data/caddy/pki/authorities/local/root.crt", $ca))) { Start-Sleep -Seconds 1 }
    }
    if (Test-Path $ca) {
        $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $ca
        $sha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($cert.RawData)).Replace("-", ":")
        Write-Ok "argus-root-ca.crt — SHA-256 $sha"
        Write-Host "    Tin cậy trên máy Windows của giám thị (quyền quản trị): Import-Certificate -FilePath argus-root-ca.crt -CertStoreLocation Cert:\LocalMachine\Root"
    } else {
        Write-Warn "Chưa lấy được root CA — thử lại: docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ."
    }
}

$elapsed = [int]((Get-Date) - $Started).TotalSeconds
Write-Step "Hoàn tất sau $elapsed giây"
Write-Host "  Console:      $(Get-EnvValue 'ARGUS_PUBLIC_URL')"
Write-Host "  Edge (mTLS):  $(Get-EnvValue 'ARGUS_EDGE_URL')"
Write-Host "  Tường lửa:    mở TCP $(Get-EnvValue 'ARGUS_HTTP_PORT'),$(Get-EnvValue 'ARGUS_HTTPS_PORT'),$(Get-EnvValue 'ARGUS_EDGE_PORT'),$(Get-EnvValue 'ARGUS_S3_PORT'),$(Get-EnvValue 'ARGUS_RTSP_PORT') và UDP $(Get-EnvValue 'ARGUS_WEBRTC_UDP_PORT') cho LAN điểm thi"
Write-Host "  Tiếp theo:    đăng nhập bằng mật khẩu tạm → đổi mật khẩu → cài xác thực hai lớp → tạo điểm thi, phòng, Edge"
Write-Host "  Vận hành:     docker compose ps | logs -f api | down (giữ dữ liệu) — sao lưu: docs/ops/backup-restore.md"
Pop-Location
