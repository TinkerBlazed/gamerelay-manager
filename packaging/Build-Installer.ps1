param(
  [string]$Version = '0.2.0',
  [string]$Iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
  [string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid release version' }
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
if (-not (Test-Path -LiteralPath $Iscc -PathType Leaf)) { throw 'Install official Inno Setup first or pass -Iscc.' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root "dist\v$Version" }
$OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $OutputDirectory) { throw 'Release output already exists; choose a fresh directory.' }
Push-Location -LiteralPath $root
try {
    if (git status --porcelain) { throw 'Commit all intended changes before packaging.' }
    $commit = (git rev-parse HEAD).Trim()
    New-Item -ItemType Directory -Path $OutputDirectory | Out-Null
    $zip = Join-Path $OutputDirectory "GameRelay-Manager-$Version-source.zip"
    git archive --format=zip --prefix=GameRelay-Manager/ --output=$zip $commit
    if ($LASTEXITCODE -ne 0) { throw 'Source archive failed.' }
    $work = Join-Path $OutputDirectory 'source'
    Expand-Archive -LiteralPath $zip -DestinationPath $work
    $stage = Join-Path $work 'GameRelay-Manager'
    $script = Join-Path $stage 'packaging\GameRelay.iss'
    & $Iscc "/DAppVersion=$Version" "/DStageDir=$stage" "/DOutputDir=$OutputDirectory" "$script"
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }
    $exe = Join-Path $OutputDirectory "GameRelay-Manager-$Version-win-x64-setup.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Installer was not generated.' }
    $hashes = @($exe,$zip) | ForEach-Object {
        $hash = (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $([IO.Path]::GetFileName($_))"
    }
    $hashes | Set-Content -LiteralPath (Join-Path $OutputDirectory 'SHA256SUMS.txt') -Encoding ascii
    [pscustomobject]@{commit=$commit;version=$Version;installer=$exe;source=$zip;stage=$stage}
} finally { Pop-Location }
