; Script de Inno Setup para generar el instalador único de Wynik en Windows (Wynik_Setup.exe).
;
; Requisitos previos (en Windows, desde la raíz de Wynik-app):
;   1. Haber compilado dist\Wynik\Wynik.exe con scripts\wynik_windows.spec
;   2. Tener instalado Inno Setup 6 (https://jrsoftware.org/isdl.php o: winget install JRSoftware.InnoSetup)
;
; Uso desde PowerShell/CMD en la raíz de Wynik-app:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" scripts\wynik_installer.iss
;
; Salida:
;   dist\Wynik_Setup.exe

#define MyAppName "Wynik"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Wynik"
#define MyAppExeName "Wynik.exe"

[Setup]
AppId={{B4E7D1A2-8C3F-4E91-9A52-6F1D8E2B4C90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
SourceDir=..
OutputDir=dist
OutputBaseFilename=Wynik_Setup
SetupIconFile=scripts\Wynik.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\Wynik\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Wynik\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
