; Per-user installer for GameRelay Manager. No cloud provisioning or dependencies
; are invoked at install time. Only the separate first-run wizard does that.
#ifndef AppVersion
#define AppVersion "0.2.0"
#endif
#ifndef StageDir
#define StageDir ".."
#endif
#ifndef OutputDir
#define OutputDir "..\dist"
#endif
[Setup]
AppId={{5D8D30A5-7EA3-491A-B505-68973E55E7F5}
AppName=GameRelay Manager
AppVersion={#AppVersion}
AppVerName=GameRelay Manager {#AppVersion}
AppPublisher=TinkerBlazed
AppPublisherURL=https://github.com/TinkerBlazed/gamerelay-manager
AppSupportURL=https://github.com/TinkerBlazed/gamerelay-manager/issues
AppUpdatesURL=https://github.com/TinkerBlazed/gamerelay-manager/releases
DefaultDirName={localappdata}\Programs\GameRelay Manager
DefaultGroupName=GameRelay Manager
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=GameRelay-Manager-{#AppVersion}-win-x64-setup
SetupIconFile={#StageDir}\relay-manager.ico
UninstallDisplayIcon={app}\relay-manager.ico
UninstallDisplayName=GameRelay Manager
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
VersionInfoVersion={#AppVersion}
VersionInfoCompany=TinkerBlazed
VersionInfoDescription=GameRelay Manager Windows installer
VersionInfoProductName=GameRelay Manager
VersionInfoProductVersion={#AppVersion}
[Files]
Source: "{#StageDir}\Start GameRelay.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\Configure GameRelay.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_manager.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_catalog.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_core.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_settings.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_provision.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_setup_windows.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_wizard.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay_server.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\login_cli.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\install-relay.sh"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\firewall.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\firewall-group.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\relay-manager.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\ROADMAP.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\SETUP.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\SETUP.html"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\GameRelay Manager"; Filename: "{app}\Start GameRelay.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\relay-manager.ico"
Name: "{group}\GameRelay Setup Guide"; Filename: "{app}\SETUP.html"; WorkingDir: "{app}"
[UninstallDelete]
; The per-install Python environment is app-generated. User relay configuration,
; credentials, journal, profiles, tunnel and OCI resources live outside {app}.
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\__pycache__"
