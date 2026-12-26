; Inno Setup 6. Built by build.bat, which passes the version.
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6B0F4B0C-6C1E-4C55-9A53-0E0E3B7D51C4}
AppName=Oscanner
AppVersion={#Version}
AppPublisher=CheemsGalaxy
AppPublisherURL=https://github.com/CheemsGalaxy/OscannerGI
DefaultDirName={autopf}\Oscanner
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
Compression=lzma2/ultra64
SolidCompression=yes
LZMANumBlockThreads=1
WizardStyle=modern
UninstallDisplayIcon={app}\Oscanner.exe
OutputDir=.
OutputBaseFilename=Oscanner-Setup-{#Version}

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Old libraries must not stay behind after an update
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Oscanner\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Oscanner"; Filename: "{app}\Oscanner.exe"
Name: "{autodesktop}\Oscanner"; Filename: "{app}\Oscanner.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Oscanner.exe"; Description: "{cm:LaunchProgram,Oscanner}"; Flags: postinstall nowait skipifsilent shellexec
