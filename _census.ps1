
$all = Get-CimInstance Win32_Process
$py = @($all | Where-Object { $_.Name -eq "python.exe" })
Write-Output ("the python processes: " + $py.Count)
$out = @()
foreach ($p in $py) {
  $c = $p.CommandLine
  if ($c -and $c -like "*asi_discovery*") {
    $out += ($p.ProcessId.ToString() + "  " + $c)
  }
}
$out | ForEach-Object { Write-Output $_ }
