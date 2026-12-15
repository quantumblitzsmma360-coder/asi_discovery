
$all = Get-CimInstance Win32_Process
$py = @($all | Where-Object { $_.Name -eq "python.exe" -and $_.CommandLine -like "*asi_discovery*" })
Write-Output ("the asi processes: " + $py.Count)
foreach ($p in $py) {
  $c = $p.CommandLine
  $name = "?"
  if ($c -match "asi_discovery\\([a-zA-Z_0-9]+\.py)") { $name = $Matches[1] }
  Write-Output ("  " + $p.ProcessId + "  " + $name)
}
