; Inno Setup script. Build: ISCC /DAppVersion=0.2 installer\nous.iss  (run after PyInstaller made dist\Nous)
#ifndef AppVersion
  #define AppVersion "0.0"
#endif
[Setup]
AppId={{6C1B7E52-3A0E-4B8D-9E55-0A7D2F4C91B1}
AppName=Nous
AppVersion={#AppVersion}
AppPublisher=OpenFSAI
AppPublisherURL=https://openfsai.com
DefaultDirName={localappdata}\Programs\Nous
DefaultGroupName=Nous
PrivilegesRequired=lowest
CloseApplications=force
RestartApplications=no
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=Nous-Setup
SetupIconFile=..\ui\nous.ico
UninstallDisplayIcon={app}\Nous.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Add a Nous shortcut to my desktop"; Flags: checkedonce

[Files]
Source: "..\dist\Nous\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Nous"; Filename: "{app}\Nous.exe"
Name: "{autodesktop}\Nous"; Filename: "{app}\Nous.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Nous.exe"; Description: "Open Nous"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; your settings and history in %APPDATA%\Nous are kept on purpose; delete that folder to remove them
Type: filesandordirs; Name: "{app}"
