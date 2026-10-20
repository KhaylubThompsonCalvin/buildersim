<#
Manors Bid physical-phone test: temporary Windows Firewall change (Option B), 2026-10-14.
Run in PowerShell opened as Administrator:

  & 'C:\Users\Admin\Projects\_worktrees\manors-bid-demo\scripts\lan_firewall.ps1' -Action Setup   -PhoneIP 192.168.88.NN
  & 'C:\Users\Admin\Projects\_worktrees\manors-bid-demo\scripts\lan_firewall.ps1' -Action Status
  & 'C:\Users\Admin\Projects\_worktrees\manors-bid-demo\scripts\lan_firewall.ps1' -Action Cleanup

Setup:   1) records, then DISABLES the enabled inbound Allow rules for the main Python 3.13 interpreter
            (they allow every port from every address on Public networks). They are NOT re-enabled
            by Cleanup: they stay disabled until the owner's separate security review.
         2) ADDS one rule: inbound, allow, TCP, local port 5300, local address 192.168.88.29,
            interface "Ethernet", profile Public, program = the Python 3.13 interpreter,
            remote address = the phone's single address. Nothing else.
Cleanup: removes only that one rule. Nothing else changes.
Status:  shows the temporary rule's filters, the state of the recorded Python rules, and what listens on 5300.
#>
param(
  [Parameter(Mandatory)][ValidateSet('Setup', 'Status', 'Cleanup')][string]$Action,
  [string]$PhoneIP
)
$ErrorActionPreference = 'Stop'
$RuleName = 'ManorsBid demo TEMP 5300'
$Python = 'C:\Users\Admin\AppData\Local\Programs\Python\Python313\python.exe'
$ThisPC = '192.168.88.29'
$Record = Join-Path $env:USERPROFILE 'manors-demo-firewall-2026-10-14.txt'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($Action -ne 'Status' -and -not $admin) { throw 'Open PowerShell as Administrator for Setup or Cleanup.' }

function Show-Status {
  $r = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
  if ($r) {
    $a = $r | Get-NetFirewallAddressFilter; $p = $r | Get-NetFirewallPortFilter; $f = $r | Get-NetFirewallApplicationFilter; $i = $r | Get-NetFirewallInterfaceFilter
    "TEMP RULE: enabled {0}, {1} {2}, profile {3}" -f $r.Enabled, $r.Direction, $r.Action, $r.Profile
    "  protocol {0}, local port {1}, local address {2}, remote address {3}" -f $p.Protocol, ($p.LocalPort -join ','), ($a.LocalAddress -join ','), ($a.RemoteAddress -join ',')
    "  program {0}, interface {1}" -f $f.Program, ($i.InterfaceAlias -join ',')
  } else { "TEMP RULE: not present" }
  if (Test-Path $Record) {
    "RECORDED PYTHON 3.13 RULES (left disabled for the security review):"
    foreach ($n in Get-Content $Record) { $x = Get-NetFirewallRule -Name $n -ErrorAction SilentlyContinue; if ($x) { "  {0} | enabled {1} | profile {2}" -f $x.DisplayName, $x.Enabled, $x.Profile } }
  }
  $l = Get-NetTCPConnection -LocalPort 5300 -State Listen -ErrorAction SilentlyContinue
  if ($l) { $l | ForEach-Object { "LISTENING: {0}:{1} (pid {2})" -f $_.LocalAddress, $_.LocalPort, $_.OwningProcess } } else { "LISTENING on 5300: nothing" }
}

switch ($Action) {
  'Setup' {
    $ip = [System.Net.IPAddress]::None
    if (-not $PhoneIP -or -not [System.Net.IPAddress]::TryParse($PhoneIP, [ref]$ip) -or -not $PhoneIP.StartsWith('192.168.88.') -or $PhoneIP -eq $ThisPC) {
      throw "PhoneIP must be the phone's single address on this network (192.168.88.x, not $ThisPC)."
    }
    if (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue) { throw "$RuleName already exists; run Cleanup first." }
    $broad = Get-NetFirewallRule -Direction Inbound | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' -and (($_ | Get-NetFirewallApplicationFilter).Program -ieq $Python) }
    if ($broad) {
      $broad.Name | Set-Content -Path $Record -Encoding utf8
      $broad | Disable-NetFirewallRule
      "Disabled $(@($broad).Count) Python 3.13 allow rule(s); names recorded in $Record (Cleanup does not re-enable them)."
    } else { "No enabled Python 3.13 allow rules found." }
    New-NetFirewallRule -DisplayName $RuleName -Description 'Temporary: Manors Bid demo, physical-phone test only. Remove with lan_firewall.ps1 -Action Cleanup.' `
      -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5300 -LocalAddress $ThisPC -RemoteAddress $PhoneIP `
      -InterfaceAlias 'Ethernet' -Profile Public -Program $Python | Out-Null
    "Added $RuleName for $PhoneIP."
    Show-Status
  }
  'Status' { Show-Status }
  'Cleanup' {
    $r = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
    if ($r) { $r | Remove-NetFirewallRule; "Removed $RuleName." } else { "$RuleName was not present." }
    Show-Status
  }
}
