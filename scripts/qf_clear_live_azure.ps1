# Azure RunPowerShellScript / QuantumFlow-01. Read-only Clear Demo probe.
$ErrorActionPreference='Stop'
$root='C:\QuantumFlow'
$terminal=Join-Path $root 'mt5-clear-demo\terminal\terminal64.exe'
$python=Join-Path $root 'mt5-lab\venv\Scripts\python.exe'
if(-not (Test-Path -LiteralPath $python)){throw 'MT5 Python venv missing'}
$p=@(Get-CimInstance Win32_Process -Filter "Name='terminal64.exe'" | Where-Object {$_.ExecutablePath -eq $terminal -and $_.SessionId -gt 0})
if($p.Count -ne 1){throw 'One active interactive Clear terminal required; do not start a terminal automatically'}
$owner=Invoke-CimMethod -InputObject $p[0] -MethodName GetOwner
$sid=(Invoke-CimMethod -InputObject $p[0] -MethodName GetOwnerSid).Sid
$profile=(Get-CimInstance Win32_UserProfile -Filter "SID='$sid'").LocalPath
if(-not $profile){throw 'Interactive profile missing'}
$name='QF-Live-'+[Guid]::NewGuid().ToString('N')
$tmp=Join-Path $profile ('AppData\Local\Temp\'+$name)
$null=New-Item -ItemType Directory -Path $tmp
try {
    $probe=Join-Path $tmp 'qf_clear_live_probe.py'
    $out=Join-Path $tmp 'result.json'
    $stderr=Join-Path $tmp 'stderr.txt'
    $shim=Join-Path $tmp 'invoke.ps1'
    $raw='https://raw.githubusercontent.com/dejairps85-afk/ai-trading-agent/25b83f7a9fba93bf0ae2e4b6fe2f4bc7f6dc1f55/scripts/qf_clear_live_probe.py'
    Invoke-WebRequest -UseBasicParsing -Uri $raw -OutFile $probe
    if((Get-FileHash -LiteralPath $probe -Algorithm SHA256).Hash.ToLowerInvariant() -ne '5255fedc1effb999662988c6afe91c42e2ff0cd55b8082ac9c6e90e9f5abdd1d'){throw 'Probe SHA-256 mismatch'}
    $testout=Join-Path $tmp 'self-test.txt'
    $testerr=Join-Path $tmp 'self-test.err'
    $test=Start-Process -FilePath $python -ArgumentList ('"'+$probe+'" --self-test') -Wait -PassThru -NoNewWindow -RedirectStandardOutput $testout -RedirectStandardError $testerr
    if($test.ExitCode -ne 0){Get-Content -LiteralPath $testerr -Tail 8;throw 'Probe self-test failed'}
    'SELF_TEST_OK'
    $line='& "'+$python+'" "'+$probe+'" --output "'+$out+'" --samples 60 --interval 0.5 2> "'+$stderr+'"; exit $LASTEXITCODE'
    Set-Content -LiteralPath $shim -Value $line -Encoding UTF8
    $act=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -File "'+$shim+'"') -WorkingDirectory $tmp
    $pr=New-ScheduledTaskPrincipal -UserId ($owner.Domain+'\'+$owner.User) -LogonType Interactive -RunLevel Limited
    $null=Register-ScheduledTask -TaskName $name -Action $act -Principal $pr
    Start-ScheduledTask -TaskName $name
    for($i=0;$i -lt 45;$i++){
        Start-Sleep -Seconds 2
        if((Test-Path -LiteralPath $out) -and (Get-ScheduledTask -TaskName $name).State -ne 'Running'){break}
    }
    if(-not (Test-Path -LiteralPath $out)){
        if(Test-Path -LiteralPath $stderr){Get-Content -LiteralPath $stderr -Tail 8}
        throw ('Probe did not create JSON; task code '+(Get-ScheduledTaskInfo -TaskName $name).LastTaskResult)
    }
    $result=Get-Content -LiteralPath $out -Raw | ConvertFrom-Json
    $saved=Join-Path (Join-Path $root 'mt5-clear-demo') ($name+'.json')
    Copy-Item -LiteralPath $out -Destination $saved
    'AUDIT_FILE '+(Split-Path $saved -Leaf)+' SHA256 '+(Get-FileHash -LiteralPath $saved -Algorithm SHA256).Hash
    if($result.status -ne 'OBSERVATION_ONLY'){'BLOCKED '+$result.reason;return}
    'OBSERVATION_ONLY '+$result.started_utc
    foreach($s in $result.symbols.PSObject.Properties){
        $v=$s.Value
        $h=[ordered]@{}
        if($v.history){foreach($m in $v.history.PSObject.Properties){$h[$m.Name]=@{status=$m.Value.status;rows=$m.Value.counts.rows;crossed=$m.Value.counts.crossed;flags=$m.Value.counts.unknown_or_conflicting;ms=$m.Value.local_api_ms;code=$m.Value.code}}}
        @{symbol=$s.Name;lookup_error=$v.lookup_error;book=$v.book;latest=$v.latest_tick;history=$h}|ConvertTo-Json -Compress -Depth 6
    }
} finally {
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
