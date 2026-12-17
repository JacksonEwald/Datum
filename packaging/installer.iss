; Makes Datum-<version>-setup.exe. Built by GitHub:
;   ISCC /DVersion=0.1.0 packaging\installer.iss
; It installs for one person, so it never needs an administrator password.

[Setup]
AppId={{6E0B6F0B-5C0A-4F0E-9D5C-2B7D9A41C3D8}
AppName=Datum
AppVersion={#Version}
AppVerName=Datum {#Version}
AppPublisher=Jackson Ewald
AppPublisherURL=https://github.com/JacksonEwald/Datum
DefaultDirName={autopf}\Datum
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
LicenseFile=..\LICENSE
SetupIconFile=datum.ico
UninstallDisplayIcon={app}\Datum.exe
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
OutputDir=..\dist
OutputBaseFilename=Datum-{#Version}-setup

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the desktop"; Flags: unchecked

[InstallDelete]
; Old library files must not mix with the new ones. Designs are never kept here.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Datum\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Datum"; Filename: "{app}\Datum.exe"
Name: "{autodesktop}\Datum"; Filename: "{app}\Datum.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Datum.exe"; Description: "Open Datum"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Datum.exe"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/UPDATE') = 0 then
      Result := True;
end;

function InitializeSetup: Boolean;
begin
  // Datum starts this and then closes. Give it a moment to finish.
  if IsUpdate then
    Sleep(3000);
  Result := True;
end;
