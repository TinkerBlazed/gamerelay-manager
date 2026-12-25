param(
 [Parameter(Mandatory)][ValidateSet('add','remove')][string]$Action,
 [Parameter(Mandatory)][ValidateSet('tcp','udp')][string]$Protocol,
 [Parameter(Mandatory)][ValidateRange(1024,65535)][int]$PublicPort,
 [Parameter(Mandatory)][ValidateRange(1024,65535)][int]$LocalPort
)
$ErrorActionPreference='Stop'
$blocked=@(2049,2375,2376,3306,3389,5432,5678,5900,5985,5986,6379,6443,8443,9200,27017,51820)
if ($PublicPort -in $blocked -or $LocalPort -in $blocked) { throw 'Reserved port' }
$name="GameRelay-$Protocol-$PublicPort-$LocalPort"
try {
  $old=Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
  if($old) { $old | Remove-NetFirewallRule }
  if($Action -eq 'add'){
    New-NetFirewallRule -Name $name -DisplayName "GameRelay Manager: $Protocol $PublicPort to $LocalPort" -Direction Inbound -Action Allow -Protocol $Protocol -LocalPort $LocalPort -LocalAddress 10.77.88.2 -RemoteAddress 10.77.88.1 -InterfaceAlias gamerelay -Profile Any | Out-Null
    if(!(Get-NetFirewallRule -Name $name -ErrorAction Stop)){throw 'Firewall rule missing'}
  } else {if(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue){throw 'Firewall rule remains'}}
  exit 0
} catch { Write-Error $_; exit 1 }
