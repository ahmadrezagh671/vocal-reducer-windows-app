; Compiled by build_installer.bat (Inno Setup 6 or newer).
#define AppName "Vocal Reducer App"
#define AppVersion "1.0"

[Setup]
AppId={{7F3C1B52-9A4E-4D0B-B6C1-2E8A5D93F714}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisherURL=https://github.com/ahmadrezagh671/vocal-reducer-windows-app
AppSupportURL=https://github.com/ahmadrezagh671/vocal-reducer-windows-app/issues
; Per-user folder: no admin rights needed, and the app must be able to write next to itself.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\VocalReducerApp
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
SourceDir=..
OutputDir=dist
OutputBaseFilename=VocalReducerApp-Setup-{#AppVersion}
LicenseFile=LICENSE
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\VocalReducerApp.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
; build_installer.bat puts the .exe and everything it needs in this folder.
Source: "dist\VocalReducerApp\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion; Excludes: "__pycache__,*.pyc"

[InstallDelete]
; Leftovers from an older version.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\DemucsVocalReducer.exe"
Type: files; Name: "{autoprograms}\Demucs Vocal Reducer.lnk"
Type: files; Name: "{autodesktop}\Demucs Vocal Reducer.lnk"
Type: files; Name: "{app}\start.bat"
Type: files; Name: "{app}\setup.bat"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\VocalReducerApp.exe"; WorkingDir: "{app}"; AppUserModelID: "VocalReducerApp"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\VocalReducerApp.exe"; WorkingDir: "{app}"; AppUserModelID: "VocalReducerApp"; Tasks: desktopicon

[Run]
Filename: "{app}\VocalReducerApp.exe"; Description: "Start {#AppName}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Downloaded components. "runtime" (private Python) stays: Windows registers it, and a reinstall reuses it.
; Songs in Music\Vocal Reducer App are never touched.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\setup"
Type: filesandordirs; Name: "{app}\env"
Type: filesandordirs; Name: "{app}\ffmpeg"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\temp"
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\data"
