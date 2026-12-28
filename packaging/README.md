# Installer and WinGet submission workflow

Build from a clean, committed checkout using official Inno Setup:

```powershell
.\packaging\Build-Installer.ps1 -Version 0.2.0
```

The build archives tracked source before compiling a per-user WinGet-compatible x64 installer. It installs only app files and Start-menu shortcuts; no cloud action, network port opening, credential access, or Python dependency setup occurs during installation. First launch runs the existing launcher, which installs the pinned OCI dependencies and shows the guarded setup wizard. The WinGet manifest can declare Python 3.13 as a dependency.

Run the installer with /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- in a separate Windows test environment; verify the Apps & Features registration, exact files and shortcuts, reinstallation/upgrade, and uninstall. Do not install over an active personal relay. Uninstall removes program files and their generated venv, not the user's local settings, SSH/WireGuard keys, OCI resources, active tunnel or game mappings. Disable forwarding and retire the relay deliberately before uninstalling.

Publish version-specific, immutable installer and source ZIP assets with SHA256SUMS.txt. The public WinGet catalog requires a multi-file manifest submitted to microsoft/winget-pkgs and accepted by its maintainers. Validate with winget validate. Do not bypass security scanners or change local WinGet security policy to force an install.
