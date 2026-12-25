param(
 [Parameter(Mandatory)][ValidateSet('add','remove')][string]$Action,
 [Parameter(Mandatory)][ValidatePattern('^(tcp|udp):[0-9]{4,5}:[0-9]{4,5}(,(tcp|udp):[0-9]{4,5}:[0-9]{4,5}){0,7}$')][string]$Mappings
)
$ErrorActionPreference='Stop'
$items=@($Mappings -split ',')
$script=Join-Path $PSScriptRoot 'firewall.ps1'
$blocked=@(2049,2375,2376,3306,3389,5432,5678,5900,5985,5986,6379,6443,8443,9200,27017,51820)
$parsed=@(foreach($item in $items){
 $proto,$pub,$local=$item -split ':'
 $p=[int]$pub;$l=[int]$local
 if($p -lt 1024 -or $p -gt 65535 -or $l -lt 1024 -or $l -gt 65535 -or $p -in $blocked -or $l -in $blocked){throw 'Invalid game port'}
 [pscustomobject]@{Proto=$proto;Public=$p;Local=$l}
})
function Apply-One($row,$action){
 & powershell.exe -NoProfile -NonInteractive -File $script -Action $action -Protocol $row.Proto -PublicPort $row.Public -LocalPort $row.Local
 if($LASTEXITCODE -ne 0){throw 'Scoped firewall helper failed'}
}
$worked=@()
try{
 foreach($row in $parsed){Apply-One $row $Action;$worked+=$row}
 exit 0
}catch{
 if($Action -eq 'add'){foreach($row in $worked){try{Apply-One $row 'remove'}catch{}}}
 else{foreach($row in $parsed){try{Apply-One $row 'remove'}catch{}}}
 exit 1
}
