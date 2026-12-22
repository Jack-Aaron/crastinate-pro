[Setup]
AppId=Crastinate.Pro
AppName=Crastinate Pro
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Crastinate Pro
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0
ChangesEnvironment=yes
ChangesAssociations=yes
OutputDir=..\dist
OutputBaseFilename=Crastinate-Pro-Setup
UninstallDisplayIcon={app}\runtime\python.exe
CloseApplications=no
RestartApplications=no
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\dist\crast-native\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Crastinate Pro"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\worker.py"" start"; AppUserModelID: "Crastinate.Pro"; AppUserModelToastActivatorCLSID: "286943D9-8538-45A9-8509-9D022396A58B"
Name: "{userstartup}\Crastinate Pro"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\worker.py"" start"

[Registry]
Root: HKCU; Subkey: "Software\Classes\crastinate-pro"; ValueType: string; ValueData: "URL:Crastinate Pro reminder"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\crastinate-pro"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\crastinate-pro\shell\open\command"; ValueType: string; ValueData: """{app}\runtime\pythonw.exe"" ""{app}\worker.py"" activate ""%1"""

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\worker.py"" start"; Flags: nowait

[UninstallRun]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\worker.py"" uninstall"; RunOnceId: "StopCrast"; Flags: waituntilterminated

[Code]
const
  OwnerKey = 'Software\Crastinate Pro';

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Worker, Handler: String;
  Code: Integer;
begin
  Result := '';
  Worker := ExpandConstant('{app}\runtime\pythonw.exe');
  if RegKeyExists(HKCU, 'Software\Classes\crastinate-pro') then begin
    if not RegQueryStringValue(HKCU, 'Software\Classes\crastinate-pro\shell\open\command', '', Handler)
       or (CompareText(Handler, '"' + Worker + '" "' + ExpandConstant('{app}\worker.py') + '" activate "%1"') <> 0) then begin
      Result := 'The crastinate-pro protocol is already registered to another application.';
      exit;
    end;
  end;
  if FileExists(Worker) then begin
    if not RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Crastinate.Pro_is1') then begin
      Result := 'A different worker already exists in the target folder.';
      exit;
    end;
    if not Exec(Worker, '"' + ExpandConstant('{app}\worker.py') + '" stop', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      Result := 'Could not stop the reminder worker. Close Crastinate Pro and retry.';
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  P, Dir, NewPath: String;
begin
  if CurStep <> ssPostInstall then exit;
  Dir := ExpandConstant('{app}');
  P := '';
  if RegValueExists(HKCU, 'Environment', 'Path') and
     not RegQueryStringValue(HKCU, 'Environment', 'Path', P) then
    RaiseException('Could not read user PATH.');
  if Pos(';' + Lowercase(Dir) + ';', ';' + Lowercase(P) + ';') = 0 then begin
    NewPath := Dir;
    if P <> '' then NewPath := P + ';' + Dir;
    if not RegWriteStringValue(HKCU, OwnerKey, 'PathEntry', Dir) or
       not RegWriteStringValue(HKCU, 'Environment', 'Path', NewPath) then
      RaiseException('Could not update user PATH.');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  P, Dir: String;
  Index: Integer;
begin
  if CurUninstallStep <> usUninstall then exit;
  if not RegQueryStringValue(HKCU, OwnerKey, 'PathEntry', Dir) then exit;
  if CompareText(Dir, ExpandConstant('{app}')) <> 0 then exit;
  if RegQueryStringValue(HKCU, 'Environment', 'Path', P) then begin
    Index := Pos(';' + Lowercase(Dir) + ';', ';' + Lowercase(P) + ';');
    if Index > 0 then begin
      if Index = 1 then Delete(P, 1, Length(Dir) + 1)
      else Delete(P, Index - 1, Length(Dir) + 1);
      if not RegWriteStringValue(HKCU, 'Environment', 'Path', P) then
        MsgBox('Could not remove Crastinate Pro from the user PATH.', mbError, MB_OK);
    end;
  end;
  RegDeleteValue(HKCU, OwnerKey, 'PathEntry');
  RegDeleteKeyIfEmpty(HKCU, OwnerKey);
end;
