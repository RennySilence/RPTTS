{ Session 35: the installation folder checks (RPTTS.iss [Code] includes this; benchmarks\checks\install_dir_harness.iss
  tests it on its own). Plain functions: no wizard controls, so a harness can call them.

  Why these rules:
  - The voice engines' environments sit inside the install folder, and their deepest files are about 160 characters
    below it (torch's licence files; measured on the developer's environments, uv's cache adds about 30 during setup).
    Without Windows' long paths (LongPathsEnabled, off by default) a path stops at 260 characters, so the folder must
    stay short: 64 characters fits every default %LOCALAPPDATA%\Programs\RPTTS. With long paths on, 120.
  - RPTTS installs per user without administrator rights, so the folder has to be writable by the user.
  - The uninstaller deletes the folder's RPTTS parts (models, python, tools, the .venv-* folders): never a drive's
    root, the original RTTS's folders or RPTTS's own settings folder.
  - Session 41: the AMD Experimental edition installs beside the public RPTTS (its own AppId): neither may go in,
    inside or around the other's folder (OtherGuid: the other one's AppId, from RPTTS.iss), or into either's data
    folder (RTTS-Custom, RPTTS-AMD). }

#ifndef OtherGuid
  #define OtherGuid "377B3B3C-3B87-477F-B3DB-9BE79FF8033F"
#endif

const
  DRIVE_REMOVABLE = 2;
  DRIVE_REMOTE = 4;
  DRIVE_CDROM = 5;
  MaxDirShort = 64;
  MaxDirLong = 120;

function GetDriveTypeOf(lpRootPathName: String): Cardinal;
  external 'GetDriveTypeW@kernel32.dll stdcall';

{ Windows' long paths (HKLM, readable without administrator rights) }
function LongPathsOn: Boolean;
var
  V: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM, 'SYSTEM\CurrentControlSet\Control\FileSystem', 'LongPathsEnabled', V) and (V = 1);
end;

function MaxDirLen: Integer;
begin
  if LongPathsOn then Result := MaxDirLong else Result := MaxDirShort;
end;

function SameOrInside(const Dir, Parent: String): Boolean;
begin
  Result := Pos(Lowercase(AddBackslash(Parent)), Lowercase(AddBackslash(Dir))) = 1;
end;

{ The other RPTTS's install folder (public <-> AMD Experimental), '' = not installed }
function OtherRpttsDir: String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#OtherGuid}}_is1',
    'Inno Setup: App Path', Result) then
    Result := '';
  Result := RemoveBackslashUnlessRoot(Trim(Result));
end;

function DriveRoot(const Dir: String): String;
begin
  Result := AddBackslash(ExtractFileDrive(Dir));
end;

{ The nearest folder that exists: Dir itself, or the parent it would be made in }
function ExistingParent(const Dir: String): String;
var
  P, Up: String;
begin
  P := RemoveBackslashUnlessRoot(Dir);
  while (P <> '') and not DirExists(P) do begin
    Up := ExtractFileDir(P);
    if Up = P then begin
      P := '';
      Break;
    end;
    P := Up;
  end;
  Result := P;
end;

{ Can the user write there? A small file is written and deleted in the nearest existing folder. }
function CanWriteIn(const Dir: String): Boolean;
var
  P, F: String;
begin
  Result := False;
  P := ExistingParent(Dir);
  if P = '' then
    Exit;
  F := AddBackslash(P) + 'rptts-write-test-' + GetDateTimeString('hhnnsszzz', #0, #0) + '.tmp';
  Result := SaveStringToFile(F, 'RPTTS', False);
  if Result then
    DeleteFile(F);
end;

function DirHasFiles(const Dir: String): Boolean;
var
  R: TFindRec;
begin
  Result := False;
  if not DirExists(Dir) then
    Exit;
  if FindFirst(AddBackslash(Dir) + '*', R) then
    try
      repeat
        if (R.Name <> '.') and (R.Name <> '..') then begin
          Result := True;
          Break;
        end;
      until not FindNext(R);
    finally
      FindClose(R);
    end;
end;

{ Free space on the folder's drive, '' if Windows can't tell }
function FreeSpaceText(const Dir: String): String;
var
  Free, Total: Int64;
  Root: String;
begin
  Result := '';
  Root := DriveRoot(Dir);
  if (Length(Root) < 3) or not DirExists(Root) then
    Exit;
  if not GetSpaceOnDisk64(Root, Free, Total) then
    Exit;
  Free := Free div 107374182;   { tenths of a GB as File Explorer counts them (1024 x 1024 x 1024 bytes) }
  Result := 'Free space on ' + Root + ': ' + IntToStr(Free div 10) + '.' + IntToStr(Free mod 10) + ' GB';
end;

{ Why this folder can't be used ('' = it can). Dir is the full path the wizard would install into. }
function InstallDirProblem(const Dir: String): String;
var
  D, Root, Other: String;
  T: Cardinal;
begin
  Result := '';
  D := RemoveBackslashUnlessRoot(Trim(Dir));
  if Copy(D, 1, 2) = '\\' then begin
    Result := 'RPTTS can''t be installed on a network location. Pick a folder on a drive in this PC.';
    Exit;
  end;
  if (Length(D) < 3) or (D[2] <> ':') or (D[3] <> '\') then begin
    Result := 'Type a full folder path, for example C:\Games\RPTTS.';
    Exit;
  end;
  Root := DriveRoot(D);
  if not DirExists(Root) then begin
    Result := 'The drive ' + Root + ' isn''t there. Pick a folder on a drive in this PC.';
    Exit;
  end;
  if Length(D) <= 3 then begin
    Result := 'RPTTS needs a folder of its own, not the whole drive. Pick or type a folder on it, for example ' +
      AddBackslash(D) + 'RPTTS.';
    Exit;
  end;
  T := GetDriveTypeOf(Root);
  if T = DRIVE_REMOTE then begin
    Result := Root + ' is a network drive. RPTTS''s voice engines need a drive in this PC.';
    Exit;
  end;
  if T = DRIVE_CDROM then begin
    Result := Root + ' is a disc drive. Pick a folder on a hard drive or SSD.';
    Exit;
  end;
  if Length(D) > MaxDirLen then begin
    Result := 'This folder path is ' + IntToStr(Length(D)) + ' characters long; RPTTS allows at most ' +
      IntToStr(MaxDirLen) + ' here. The voice engines keep files deep inside the folder, and Windows refuses ' +
      'paths past 260 characters';
    if MaxDirLen = MaxDirShort then
      Result := Result + ' (long paths are off on this PC)';
    Result := Result + '. Pick a shorter path, for example ' + Root + 'RPTTS.';
    Exit;
  end;
  if SameOrInside(D, ExpandConstant('{userdocs}\RTTS')) or SameOrInside(D, ExpandConstant('{userappdata}\RTTS'))
    or SameOrInside(D, ExpandConstant('{userappdata}\RTTS-Custom'))
    or SameOrInside(D, ExpandConstant('{userappdata}\RPTTS-AMD')) then begin
    Result := 'This folder belongs to the original RTTS or holds RPTTS''s settings. Pick another folder.';
    Exit;
  end;
  Other := OtherRpttsDir;
  if (Other <> '') and (SameOrInside(D, Other) or SameOrInside(Other, D)) then begin
    Result := 'Another RPTTS is installed in ' + Other + '. Each RPTTS needs its own folder (they install side by ' +
      'side): pick a folder outside it.';
    Exit;
  end;
  if not CanWriteIn(D) then begin
    Result := 'Setup can''t write to this folder. RPTTS installs just for you, without administrator rights, so ' +
      'folders such as Program Files can''t be used. Pick a folder in your user folder or on another drive.';
    Exit;
  end;
end;

{ Something to confirm before using this folder ('' = nothing) }
function InstallDirWarning(const Dir: String): String;
var
  D: String;
begin
  Result := '';
  D := RemoveBackslashUnlessRoot(Trim(Dir));
  if DirHasFiles(D) and not FileExists(AddBackslash(D) + 'RPTTS.exe') then
    Result := 'The folder ' + D + ' already has files in it.' + NL + NL +
      'RPTTS adds its own files and folders there (models, python, tools, the voice engines), and uninstalling RPTTS ' +
      'deletes those again. It''s safer to use an empty or new folder, for example ' + AddBackslash(D) + 'RPTTS.';
  if GetDriveTypeOf(DriveRoot(D)) = DRIVE_REMOVABLE then begin
    if Result <> '' then
      Result := Result + NL + NL;
    Result := Result + DriveRoot(D) + ' is a removable drive. RPTTS works from it only while it is plugged in, ' +
      'and the voice engines run slower from a slow USB stick.';
  end;
  if Result <> '' then
    Result := Result + NL + NL + 'Install into this folder anyway?';
end;
