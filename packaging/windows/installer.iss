; Inno Setup script. Build the app with PyInstaller first (see .github/workflows/windows.yml).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6CDE4663-DD9E-490E-891F-A69DF386B8A0}
AppName=Voice to Text
AppVersion={#AppVersion}
; Per-user install: no administrator prompt.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Voice to Text
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\..\build\voice-to-text.ico
UninstallDisplayIcon={app}\voice-to-text.exe
OutputDir=..\..\build\installer
OutputBaseFilename=voice-to-text-setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\build\THIRD_PARTY_LICENSES.txt

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
brazilianportuguese.DownloadingModel=Baixando o modelo de voz (cerca de 1,6 GB). Isso pode levar alguns minutos...
english.DownloadingModel=Downloading the speech model (about 1.6 GB). This can take a few minutes...

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
Name: "startup"; Description: "{cm:AutoStartProgram,Voice to Text}"; Flags: unchecked

[Files]
Source: "..\..\build\dist\voice-to-text\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\build\THIRD_PARTY_LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Voice to Text"; Filename: "{app}\voice-to-text.exe"
Name: "{userdesktop}\Voice to Text"; Filename: "{app}\voice-to-text.exe"; Tasks: desktopicon
Name: "{userstartup}\Voice to Text"; Filename: "{app}\voice-to-text.exe"; Tasks: startup

[Run]
; Waits for the model, so the first dictation does not sit on a long download.
Filename: "{app}\voice-to-text.exe"; Parameters: "--download-model"; StatusMsg: "{cm:DownloadingModel}"; Flags: skipifsilent
Filename: "{app}\voice-to-text.exe"; Description: "{cm:LaunchProgram,Voice to Text}"; Flags: nowait postinstall skipifsilent
; A silent run is the app updating itself: open it again.
Filename: "{app}\voice-to-text.exe"; Flags: nowait; Check: WizardSilent

; The history lives in %LOCALAPPDATA%\voice-to-text and is deliberately left behind on uninstall.
