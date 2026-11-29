# Lấy mẫu tài nguyên trong soak test (P6.3), mỗi $Every giây:
#  - tiến trình Edge (dòng lệnh chứa "bench-cameras" hoặc "argus-edge run"): bộ nhớ làm việc, bộ nhớ riêng, handle, luồng
#  - container Core/PostgreSQL (docker stats): CPU %, bộ nhớ
#   powershell -File tests/load/sample_procs.ps1 -Minutes 30 -Out var/load/soak-procs.csv
param(
  [int]$Minutes = 30,
  [int]$Every = 30,
  [string]$Out = "var/load/soak-procs.csv",
  [string[]]$Containers = @("argus-api-load", "argus-dev-postgres-1")
)
"time,role,id,cpu,ws_mb,private_mb,handles,threads" | Out-File -FilePath $Out -Encoding utf8
$end = (Get-Date).AddMinutes($Minutes)
while ((Get-Date) -lt $end) {
  $now = (Get-Date).ToString("s")
  $procs = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'argus-edge.exe'" |
    Where-Object { $_.CommandLine -match "bench-cameras|argus-edge(\.exe)?.? run" }
  foreach ($p in $procs) {
    $gp = Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue
    if ($gp -and $gp.WorkingSet64 -gt 100MB) {
      "$now,edge,$($gp.Id),,$([math]::Round($gp.WorkingSet64/1MB,1)),$([math]::Round($gp.PrivateMemorySize64/1MB,1)),$($gp.HandleCount),$($gp.Threads.Count)" | Out-File -FilePath $Out -Append -Encoding utf8
    }
  }
  foreach ($c in $Containers) {
    $s = docker stats --no-stream --format "{{.CPUPerc}}|{{.MemUsage}}" $c 2>$null
    if ($s) {
      $cpu, $mem = $s.Split("|")
      $used = ($mem.Split("/")[0]).Trim()
      $mb = if ($used -match "([\d\.]+)GiB") { [double]$Matches[1] * 1024 } elseif ($used -match "([\d\.]+)MiB") { [double]$Matches[1] } else { 0 }
      "$now,container,$c,$($cpu.TrimEnd('%')),$([math]::Round($mb,1)),,," | Out-File -FilePath $Out -Append -Encoding utf8
    }
  }
  Start-Sleep -Seconds $Every
}
