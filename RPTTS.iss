; Inno Setup 6.7 script for RPTTS (Roleplay Text-to-speech). Build it with make_installer.bat (see make_installer.ps1),
; which builds the exe into build\installer\RPTTS, writes README.html there and passes the version from RTTS.py.
;
; Its AppId, folder and Start menu folder are its own, so it never touches the original RTTS (or an old RTTS Custom).
; NEVER change the AppId: updates find the installed copy by it.
;
; Updates: RPTTS's updater (RTTS.py install_update) downloads RPTTS-Setup-<version>.exe from the GitHub release,
; checks its size and SHA-256, then runs it with /SILENT /SUPPRESSMSGBOXES /NORESTART /RELAUNCH=1. A silent update
; replaces the program files, re-runs a voice engine's setup only if its setup files changed, never starts new
; multi-GB downloads or VB-CABLE, and opens RPTTS again at the end.
;
; Test switch: /VBCABLETEST=1 downloads VB-CABLE, checks its SHA-256 and unpacks it, but doesn't start its installer.
; AppVer = RPTTS_FILE_VERSION (numbers only: Setup compares it with the installed one), AppDisplay = RPTTS_VERSION
#ifndef AppVer
  #define AppVer "0.9.1.1"
#endif
#ifndef AppDisplay
  #define AppDisplay "0.9.1B"
#endif
#ifndef SetupName
  #define SetupName "RPTTS-Setup-" + AppDisplay
#endif
#ifndef ExeDir
  #define ExeDir "build\installer\RPTTS"
#endif
#define AppGuid "0CC414E4-72BC-4C66-AC51-ED5AF8433D29"
#define RepoUrl "https://github.com/RennySilence/RPTTS"
; uv by Astral sets up the voice engines' Python environments (it downloads its own Python, so the PC needs none)
#define UvVer "0.13.1"
#define UvSha "3b2661a463a5baea7f5076ea2b25ab71d77f36a6c0d809e5350651792f80a672"
; VB-CABLE is VB-Audio's donationware: it may not be bundled without their distribution licence, so Setup downloads
; VB-Audio's own pack from their server, only if the user picks it, and checks it against this SHA-256.
#define VBCableZip "VBCABLE_Driver_Pack46.zip"
#ifndef VBCableUrl
  ; (a test build can point this at a local copy: ISCC /DVBCableUrl=...)
  #define VBCableUrl "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
#endif
#define VBCableSha "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"

[Setup]
AppId={{{#AppGuid}}
AppName=RPTTS
AppVersion={#AppVer}
AppVerName=RPTTS {#AppDisplay} (Beta)
AppPublisher=RennySilence
AppPublisherURL={#RepoUrl}
AppSupportURL={#RepoUrl}/issues
AppUpdatesURL={#RepoUrl}/releases
AppComments=Roleplay Text-to-speech, a custom build of RTTS (Beta)
AppCopyright=Copyright (c) 2026 RTTS contributors and RennySilence (MIT licence)
VersionInfoVersion={#AppVer}
VersionInfoProductName=RPTTS
VersionInfoProductTextVersion={#AppDisplay} Beta
VersionInfoDescription=RPTTS Setup
; Installs just for the current user (no admin prompt). The folder has to stay writable: voices and the voice
; engines' environments are put next to RPTTS.exe.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DefaultDirName={autopf}\RPTTS
DefaultGroupName=RPTTS
DisableProgramGroupPage=yes
DisableWelcomePage=no
LicenseFile=LICENSE
; the transparency page: who made RPTTS, what Setup does, what happens to your data
InfoBeforeFile=installer\before-you-install.rtf
OutputDir=installer_output
OutputBaseFilename={#SetupName}
SetupIconFile=rptts.ico
UninstallDisplayIcon={app}\RPTTS.exe
UninstallDisplayName=RPTTS (Beta)
; Tells Windows to reload icons when Setup finishes, so an update that changes the icon shows it right away
ChangesAssociations=yes
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dynamic
; installer\make_art.ps1 draws these (Midnight colours and the RPTTS mark); "dynamic" follows Windows dark mode,
; which has its own image settings: same artwork there
WizardImageFile=installer\wizard-image-100.png,installer\wizard-image-200.png
WizardSmallImageFile=installer\wizard-small-100.png,installer\wizard-small-200.png
WizardImageFileDynamicDark=installer\wizard-image-100.png,installer\wizard-image-200.png
WizardSmallImageFileDynamicDark=installer\wizard-small-100.png,installer\wizard-small-200.png
; Updating closes RPTTS first; voices, character voices and settings are kept
CloseApplications=yes
RestartApplications=no
; unpacks the uv and VB-CABLE .zip files
ArchiveExtraction=full
; a log in %TEMP% (Setup Log <date>.txt), as the transparency page says
SetupLogging=yes

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%nRPTTS (Roleplay Text-to-speech) speaks what you type in Roblox chat through a virtual microphone, so others hear it in voice chat, optionally in a character's voice. It started as a small project for roleplay, and I hope you enjoy it.%n%nRPTTS is a beta. The next pages say who made it, what this installer does and what happens to your data (in short: no data collection).
WizardInfoBefore=Before you install
InfoBeforeLabel=What RPTTS is, who made it, what this installer does and how your data is used:
SelectComponentsLabel2=RPTTS works on its own with its built-in voices. Pick the extra voices to set up now; you can add any of them later by running this installer again.
FinishedLabel=Setup has finished installing [name] on your computer.%n%nTo get started: in RPTTS, set Output device to CABLE Input. In Roblox, set your microphone to CABLE Output. Press Start (F6) and type in chat. The README (in the Start menu) explains the rest.%n%nIf you enjoy RPTTS, please also support the original RTTS project on GitHub: github.com/RobloxTTS/RTTS
FinishedLabelNoIcons=Setup has finished installing [name] on your computer.%n%nTo get started: in RPTTS, set Output device to CABLE Input. In Roblox, set your microphone to CABLE Output. Press Start (F6) and type in chat.%n%nIf you enjoy RPTTS, please also support the original RTTS project on GitHub: github.com/RobloxTTS/RTTS
FinishedRestartLabel=VB-CABLE was installed. Windows needs to restart before Roblox can use the virtual microphone. Would you like to restart now?

[Types]
Name: "recommended"; Description: "Recommended: character voices, Chatterbox, Pocket TTS and translation"
Name: "full"; Description: "Everything: also Qwen3-TTS (needs an NVIDIA graphics card)"
; InitializeWizard picks this one on a first install when no NVIDIA graphics card is found
Name: "light"; Description: "Light: Pocket TTS and translation (good without an NVIDIA graphics card)"
Name: "custom"; Description: "Custom"; Flags: iscustom

[Components]
Name: "app"; Description: "RPTTS with its built-in voices (Kokoro, Piper, eSpeak, Orpheus)"; Types: recommended full light custom; Flags: fixed
; sizes: the environment setup_rvc.ps1 / setup_engines.ps1 make (uv copies every file into each one) + Python
Name: "characters"; Description: "Character voices (RVC): speak in a character's voice"; Types: recommended full; ExtraDiskSpaceRequired: 4900000000
Name: "engines"; Description: "Extra voice engines"; Types: recommended full light
Name: "engines\chatterbox"; Description: "Chatterbox Turbo, Standard and Nano: expressive, with sound tags"; Types: recommended full; ExtraDiskSpaceRequired: 4600000000
Name: "engines\pocket"; Description: "Pocket TTS: lightweight multilingual voices that run on the processor"; Types: recommended full light; ExtraDiskSpaceRequired: 700000000
Name: "engines\qwen3"; Description: "Qwen3-TTS: the most natural voices and speaking tones (NVIDIA only)"; Types: full; ExtraDiskSpaceRequired: 4600000000
Name: "translate"; Description: "Translate my speech: English to Japanese, Mandarin, Polish, Italian, Portuguese, Russian, German or Arabic"; Types: recommended full light; ExtraDiskSpaceRequired: 150000000
; RPTTS 0.9.1: Kokoro's Japanese and Mandarin reader (setup_languages.ps1: misaki and its dictionaries, no PyTorch)
Name: "kokorolang"; Description: "Japanese and Mandarin for Kokoro (its reader, on the processor)"; Types: recommended full light; ExtraDiskSpaceRequired: 450000000

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
; First install only (later, Settings decides). Only an unticked box is passed on (CurStepChanged).
Name: "updatecheck"; Description: "Check GitHub for a new RPTTS version when RPTTS starts (it asks before installing)"; GroupDescription: "Updates:"; Check: IsFirstInstall

[InstallDelete]
; PyInstaller's folder is replaced as a whole, so files an older build had can't linger
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#ExeDir}\RPTTS.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ExeDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
; README.html and the pictures it shows (make_installer.ps1 writes them with installer\readme_html.py)
Source: "{#ExeDir}\README.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion; AfterInstall: QueueWhatsNew
Source: "{#ExeDir}\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "assets\fonts\OFL.txt"; DestDir: "{app}"; DestName: "FONT-LICENSE.txt"; Flags: ignoreversion
; the licences of everything packed into RPTTS.exe (written by installer\third_party_licenses.py in make_installer.ps1)
Source: "THIRD_PARTY_LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion
; The workers and their setup are always installed, so every part can also be set up later
Source: "rvc_worker\*.py"; DestDir: "{app}\rvc_worker"; Flags: ignoreversion
Source: "rvc_worker\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\rvc_worker"; Flags: ignoreversion
Source: "tts_worker\*.py"; DestDir: "{app}\tts_worker"; Flags: ignoreversion
Source: "tts_worker\engines\*.py"; DestDir: "{app}\tts_worker\engines"; Flags: ignoreversion
Source: "tts_worker\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\tts_worker"; Flags: ignoreversion
; Qwen3-TTS int8's CUDA kernel (built by tts_worker\kernels\build_kernels.py for the Python 3.12 / PyTorch 2.14.1
; that setup_engines.ps1 installs)
Source: "tts_worker\kernels\rtts_w8a16.cp312-win_amd64.pyd"; DestDir: "{app}\tts_worker\kernels"; Flags: ignoreversion
Source: "translate_worker\*.py"; DestDir: "{app}\translate_worker"; Flags: ignoreversion
Source: "translate_worker\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\translate_worker"; Flags: ignoreversion
Source: "g2p_worker\*.py"; DestDir: "{app}\g2p_worker"; Flags: ignoreversion
Source: "g2p_worker\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\g2p_worker"; Flags: ignoreversion
Source: "setup_rvc.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup_engines.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup_languages.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup_common.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-rvc.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-chatterbox.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-pocket.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-qwen3tts.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-translate.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-languages.txt"; DestDir: "{app}"; Flags: ignoreversion
; The voices made for RPTTS (README: "Voices made for RPTTS"): sound-tag recordings, Chatterbox voices, Qwen3-TTS
; voices. Never imported character voices (models\rvc_voices) or downloaded models.
Source: "models\vocal-fx\*"; DestDir: "{app}\models\vocal-fx"; Excludes: "*.log"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "models\chatterbox-voices\*"; DestDir: "{app}\models\chatterbox-voices"; Flags: ignoreversion
Source: "models\qwen3-voices\*"; DestDir: "{app}\models\qwen3-voices"; Flags: ignoreversion
; RPTTS 0.9.2: the Russian Pocket TTS voices (recordings made for RPTTS)
Source: "models\pocket-voices\*"; DestDir: "{app}\models\pocket-voices"; Flags: ignoreversion recursesubdirs createallsubdirs
; uv, downloaded during setup (checked by SHA-256); updates keep the one there (tools\uv-<version>.ok)
Source: "https://github.com/astral-sh/uv/releases/download/{#UvVer}/uv-x86_64-pc-windows-msvc.zip"; DestName: "uv.zip"; DestDir: "{app}\tools"; \
  Hash: "{#UvSha}"; ExternalSize: 45000000; Check: UvMissing; Flags: external download extractarchive recursesubdirs ignoreversion

[Icons]
Name: "{group}\RPTTS"; Filename: "{app}\RPTTS.exe"; Comment: "Roleplay Text-to-speech (Beta)"
Name: "{group}\RPTTS README"; Filename: "{app}\README.html"; Comment: "What RPTTS is, its voices, VB-CABLE, privacy, links and licences"
Name: "{group}\Set up character voices"; Filename: "{app}\RPTTS.exe"; Parameters: "--components rvc"; \
  Comment: "Sets up character voices (RVC); about 3 GB of downloads the first time"
Name: "{group}\Set up voice engines"; Filename: "{app}\RPTTS.exe"; Parameters: "--components"; \
  Comment: "Sets up Chatterbox, Pocket TTS, Qwen3-TTS or translation; asks which"
Name: "{group}\Set up Japanese and Mandarin for Kokoro"; Filename: "{app}\RPTTS.exe"; Parameters: "--components languages"; \
  Comment: "Sets up the reader Kokoro needs for its Japanese and Mandarin voices; about 300 MB"
Name: "{group}\Get VB-CABLE (virtual microphone)"; Filename: "https://vb-audio.com/Cable/"
Name: "{group}\Uninstall RPTTS"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RPTTS"; Filename: "{app}\RPTTS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\RPTTS.exe"; Description: "Open RPTTS"; Flags: nowait postinstall skipifsilent
Filename: "{app}\README.html"; Description: "Read the README (voices, VB-CABLE, links)"; Flags: shellexec nowait postinstall skipifsilent unchecked
; RPTTS's own updater runs this installer with /SILENT /RELAUNCH=1, so RPTTS opens again when the update is done
Filename: "{app}\RPTTS.exe"; Flags: nowait; Check: RelaunchAfterUpdate
Filename: "https://vb-audio.com/Cable/"; Description: "Open the VB-CABLE page (Roblox hears RPTTS through it)"; Flags: shellexec nowait postinstall skipifsilent unchecked; Check: not VBCableInstalled

[UninstallDelete]
Type: files; Name: "{app}\whats_new_version.txt"
; made after setup, all downloadable again: the environments, their Python and uv, the RVC base models
Type: filesandordirs; Name: "{app}\.venv-rvc"
Type: filesandordirs; Name: "{app}\.venv-chatterbox"
Type: filesandordirs; Name: "{app}\.venv-pocket"
Type: filesandordirs; Name: "{app}\.venv-qwen3tts"
Type: filesandordirs; Name: "{app}\.venv-translate"
Type: filesandordirs; Name: "{app}\.venv-languages"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\uv-cache"
Type: filesandordirs; Name: "{app}\models\rvc_base"
Type: files; Name: "{app}\setup-*.log"
Type: files; Name: "{app}\rptts-setup.lock"
Type: files; Name: "{app}\.venv-*.rptts-setup.pending"
Type: files; Name: "{app}\update_check_choice.txt"
Type: filesandordirs; Name: "{app}\rvc_worker\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\engines\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\kernels\__pycache__"
Type: filesandordirs; Name: "{app}\translate_worker\__pycache__"
Type: filesandordirs; Name: "{app}\g2p_worker\__pycache__"

[Code]
const
  VBCableKey = 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\VB:VBCABLE {87459874-1236-4469}';
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#AppGuid}}_is1';
  NL = #13#10;

var
  VBCablePage: TInputOptionWizardPage;
  DownloadPage: TDownloadWizardPage;
  GpuNote: TNewStaticText;
  FirstInstall, HasNvidia, VBCableAtStart, VBCableDownloaded, VBCableNewlyInstalled, DeleteUserData: Boolean;
  UpgradingVersion: Boolean;
  VBCableProblem, SetupProblems, ComponentOutput: String;

function YesNo(B: Boolean): String;
begin
  if B then Result := 'yes' else Result := 'no';
end;

{ RPTTS's own updater: /SILENT /RELAUNCH=1 }
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

function RelaunchAfterUpdate: Boolean;
begin
  Result := IsUpdate;
end;

function VBCableTest: Boolean;
begin
  Result := ExpandConstant('{param:VBCABLETEST|0}') = '1';
end;

{ Set once in InitializeSetup: by the time the files are in, Setup has written the uninstall key itself. }
function IsFirstInstall: Boolean;
begin
  Result := FirstInstall;
end;

function VBCableInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM64, VBCableKey) or RegKeyExists(HKLM32, VBCableKey)
    or DirExists(ExpandConstant('{commonpf64}\VB\CABLE'));
end;

function UvMissing: Boolean;
var
  Tools: String;
begin
  Tools := AddBackslash(WizardDirValue) + 'tools\';
  Result := not (FileExists(Tools + 'uv.exe') and FileExists(Tools + 'uv-{#UvVer}.ok'));
end;

{ Same test as setup_rvc.ps1 / setup_engines.ps1, which pick CUDA PyTorch when nvidia-smi is there }
function NvidiaSmiFound: Boolean;
begin
  Result := FileExists(ExpandConstant('{sys}\nvidia-smi.exe'))
    or FileExists(ExpandConstant('{commonpf64}\NVIDIA Corporation\NVSMI\nvidia-smi.exe'));
end;

function WmiFindsNvidia: Boolean;
var
  Locator, Service, Items, Item: Variant;
  I: Integer;
  Name: String;
begin
  Result := False;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Service.ExecQuery('SELECT Name FROM Win32_VideoController');
    for I := 0 to Items.Count - 1 do begin
      Item := Items.ItemIndex(I);
      Name := Item.Name;
      Log('Graphics card: ' + Name);
      if Pos('NVIDIA', Uppercase(Name)) > 0 then
        Result := True;
    end;
  except
    Log('The graphics card query failed: ' + GetExceptionMessage);
  end;
end;

function WantVBCable: Boolean;
begin
  if VBCableTest then
    Result := True
  else
    Result := (not WizardSilent) and (not VBCableAtStart) and (VBCablePage <> nil) and VBCablePage.Values[0];
end;

function InitializeSetup: Boolean;
var
  PreviousVersion: String;
  Previous, Next: Int64;
begin
  FirstInstall := not RegKeyExists(HKCU, UninstallKey);
  if RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion', PreviousVersion) and
     StrToVersion(PreviousVersion, Previous) and StrToVersion('{#AppVer}', Next) then
    UpgradingVersion := ComparePackedVersion(Previous, Next) < 0;
  Result := True;
end;

procedure QueueWhatsNew;
begin
  { Write during [Files], before either [Run] entry can launch RPTTS. }
  if UpgradingVersion then
    if not SaveStringToFile(ExpandConstant('{app}\whats_new_version.txt'), '{#AppDisplay}', False) then
      Log('Could not queue What''s New for RPTTS.');
end;

procedure InitializeWizard;
var
  I, NoteHeight: Integer;
begin
  HasNvidia := NvidiaSmiFound or WmiFindsNvidia;
  VBCableAtStart := VBCableInstalled;
  Log('First install: ' + YesNo(FirstInstall) + '; NVIDIA graphics card: ' + YesNo(HasNvidia) +
    '; VB-CABLE installed: ' + YesNo(VBCableAtStart) + '; update: ' + YesNo(IsUpdate));

  VBCablePage := CreateInputOptionPage(wpSelectTasks,
    'VB-CABLE: the virtual microphone',
    'Roblox hears RPTTS through VB-CABLE, which isn''t installed on this PC yet.',
    'VB-CABLE is a free virtual audio cable by VB-Audio Software (donationware), a separate product from RPTTS. ' +
    'RPTTS plays its speech into CABLE Input, and Roblox hears it from CABLE Output as if it were your microphone.' + NL + NL +
    'If you install it now, Setup downloads it from VB-Audio''s own server (download.vb-audio.com, 1.3 MB, checked by SHA-256) ' +
    'and opens VB-Audio''s installer: click Install Driver there. Windows asks for administrator permission, ' +
    'and your PC may need a restart afterwards.',
    True, False);
  VBCablePage.Add('Download and install VB-CABLE now (recommended)');
  VBCablePage.Add('I''ll install it later (the RPTTS Start menu folder has a Get VB-CABLE shortcut)');
  VBCablePage.Values[0] := True;

  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), SetupMessage(msgPreparingDesc), nil);

  { a note under the components list, about the graphics card and sizes }
  NoteHeight := ScaleY(42);
  WizardForm.ComponentsList.Height := WizardForm.ComponentsList.Height - NoteHeight - ScaleY(4);
  GpuNote := TNewStaticText.Create(WizardForm);
  GpuNote.Parent := WizardForm.SelectComponentsPage;
  GpuNote.AutoSize := False;
  GpuNote.WordWrap := True;
  GpuNote.Left := WizardForm.ComponentsList.Left;
  GpuNote.Width := WizardForm.ComponentsList.Width;
  GpuNote.Top := WizardForm.ComponentsList.Top + WizardForm.ComponentsList.Height + ScaleY(4);
  GpuNote.Height := NoteHeight;
  GpuNote.Anchors := [akLeft, akRight, akBottom];
  if HasNvidia then
    GpuNote.Caption := 'Sizes are the disk space each part''s setup needs (it downloads about two thirds of that). ' +
      'The voices themselves download in RPTTS the first time you pick one.'
  else
    GpuNote.Caption := 'No NVIDIA graphics card was found. Qwen3-TTS needs one; character voices and Chatterbox ' +
      'also work on the processor, but slowly. Light fits this PC best.';

  { no NVIDIA card: start from Light (a first, interactive install that didn't name a type or components) }
  if (not HasNvidia) and FirstInstall and (not WizardSilent)
    and (ExpandConstant('{param:TYPE|}') = '') and (ExpandConstant('{param:COMPONENTS|}') = '') then
    for I := 0 to WizardForm.TypesCombo.Items.Count - 1 do
      if Pos('Light', WizardForm.TypesCombo.Items[I]) = 1 then begin
        WizardForm.TypesCombo.ItemIndex := I;
        WizardForm.TypesCombo.OnChange(WizardForm.TypesCombo);
      end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (VBCablePage <> nil) and (PageID = VBCablePage.ID) and VBCableAtStart;
end;

{ VB-CABLE downloads after Install is clicked (with a progress page), before anything is installed. A failed
  download doesn't stop RPTTS's install. }
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and WantVBCable then begin
    DownloadPage.Clear;
    DownloadPage.Add('{#VBCableUrl}', '{#VBCableZip}', '{#VBCableSha}');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
        VBCableDownloaded := True;
        Log('VB-CABLE downloaded and checked.');
      except
        if DownloadPage.AbortedByUser then begin
          Log('VB-CABLE download cancelled: back to the Ready page.');
          Result := False;
        end else begin
          Log('VB-CABLE download failed: ' + GetExceptionMessage);
          SuppressibleMsgBox('VB-CABLE could not be downloaded: ' + AddPeriod(GetExceptionMessage) + NL + NL +
            'RPTTS will still be installed. You can get VB-CABLE later with the Get VB-CABLE shortcut in the ' +
            'RPTTS Start menu folder (vb-audio.com/Cable).', mbError, MB_OK, IDOK);
        end;
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

{ One line of the Ready page's download list ('' if the part isn't picked) }
function EnvLine(const Component, What, Venv, Download: String): String;
begin
  Result := '';
  if not WizardIsComponentSelected(Component) then
    Exit;
  if DirExists(AddBackslash(WizardDirValue) + Venv) then
    Result := What + ': already set up (updated only if this version changed what it needs)'
  else
    Result := What + ': ' + Download;
end;

procedure AddLine(var D: String; const Line, Space, NewLine: String);
begin
  if Line <> '' then
    D := D + Space + Line + NewLine;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
var
  S, D, Envs: String;
begin
  S := '';
  if MemoDirInfo <> '' then S := S + MemoDirInfo + NewLine + NewLine;
  if MemoTypeInfo <> '' then S := S + MemoTypeInfo + NewLine + NewLine;
  if MemoComponentsInfo <> '' then S := S + MemoComponentsInfo + NewLine + NewLine;
  if MemoTasksInfo <> '' then S := S + MemoTasksInfo + NewLine + NewLine;
  Envs := '';
  AddLine(Envs, EnvLine('characters', 'Character voices', '.venv-rvc', 'Python, PyTorch, RVC libraries and two base models (about 3 GB)'), Space, NewLine);
  AddLine(Envs, EnvLine('engines\chatterbox', 'Chatterbox', '.venv-chatterbox', 'Python, PyTorch and its libraries (about 3 GB)'), Space, NewLine);
  AddLine(Envs, EnvLine('engines\pocket', 'Pocket TTS', '.venv-pocket', 'Python, PyTorch for the processor and its libraries (about 300 MB)'), Space, NewLine);
  if WizardIsComponentSelected('engines\qwen3') and not HasNvidia then
    AddLine(Envs, 'Qwen3-TTS: skipped, it needs an NVIDIA graphics card', Space, NewLine)
  else
    AddLine(Envs, EnvLine('engines\qwen3', 'Qwen3-TTS', '.venv-qwen3tts', 'Python, PyTorch and its libraries (about 3 GB)'), Space, NewLine);
  AddLine(Envs, EnvLine('translate', 'Translation', '.venv-translate', 'Python, CTranslate2 and SentencePiece (about 40 MB)'), Space, NewLine);
  AddLine(Envs, EnvLine('kokorolang', 'Japanese and Mandarin for Kokoro', '.venv-languages', 'Python, misaki and its dictionaries (about 300 MB)'), Space, NewLine);
  D := '';
  if UvMissing then
    AddLine(D, 'uv {#UvVer} by Astral, which sets up the voice engines (github.com, about 20 MB)', Space, NewLine);
  D := D + Envs;
  if Envs <> '' then
    AddLine(D, '(Python comes from Astral''s server releases.astral.sh, the libraries from PyPI, download.pytorch.org and GitHub.)', Space, NewLine);
  if WantVBCable then
    AddLine(D, 'VB-CABLE by VB-Audio Software (download.vb-audio.com, 1.3 MB); then its own installer asks for administrator permission', Space, NewLine);
  if D <> '' then
    S := S + 'Downloaded during setup:' + NewLine + D
  else
    S := S + 'Nothing is downloaded during setup.' + NewLine;
  S := S + NewLine + 'Nothing about you or your PC is sent anywhere. The voices download in RPTTS the first time you pick one.';
  if VBCableAtStart then
    S := S + NewLine + NewLine + 'VB-CABLE is already installed.'
  else if not WantVBCable then
    S := S + NewLine + NewLine + 'VB-CABLE: you chose to install it later. Roblox can''t hear RPTTS until it is installed.';
  Result := S;
end;

{ The same text setup_rvc.ps1 / setup_engines.ps1 write to <environment>\rptts-setup.txt when a setup succeeds:
  the SHA-256 of the files that decide what the environment gets. }
function SetupStamp(const Files: String): String;
var
  Rest, Name: String;
  P: Integer;
begin
  Result := '';
  Rest := Files;
  while Rest <> '' do begin
    P := Pos(';', Rest);
    if P = 0 then begin
      Name := Rest;
      Rest := '';
    end else begin
      Name := Copy(Rest, 1, P - 1);
      Rest := Copy(Rest, P + 1, Length(Rest));
    end;
    if Result <> '' then Result := Result + ' ';
    try
      Result := Result + Lowercase(GetSHA256OfFile(ExpandConstant('{app}\') + Name));
    except
      Result := Result + 'missing';
    end;
  end;
end;

procedure LogComponentOutput(const S: String; const Error, FirstLine: Boolean);
begin
  Log(S);
  ComponentOutput := ComponentOutput + S + NL;
  if Length(ComponentOutput) > 3000 then
    Delete(ComponentOutput, 1, Length(ComponentOutput) - 3000);
  if Copy(S, 1, 3) = '== ' then
    WizardForm.StatusLabel.Caption := Copy(S, 4, 180);
end;

{ Run component setup with a hidden console and report its stages in the wizard. }
procedure SetUpEnv(const Component, What, Venv, Script, Args, Files, Size, LogName: String);
var
  Dir: String;
  Have: AnsiString;
  Code, Choice: Integer;
begin
  if not WizardIsComponentSelected(Component) then
    Exit;
  Dir := ExpandConstant('{app}\') + Venv;
  if FileExists(Dir + '\Scripts\python.exe') and not FileExists(Dir + '.rptts-setup.pending') and
    LoadStringFromFile(Dir + '\rptts-setup.txt', Have) and (Trim(String(Have)) = SetupStamp(Files + ';setup_common.ps1')) then begin
    Log(What + ': already set up, and its setup files are unchanged.');
    Exit;
  end;
  if IsUpdate and not DirExists(Dir) then begin
    Log(What + ': not set up; an update doesn''t start that (run Setup again or use the Start menu).');
    Exit;
  end;
  repeat
    ComponentOutput := '';
    WizardForm.StatusLabel.Caption := 'Setting up ' + What + ' (' + Size + ' the first time)...';
    Log('Setting up ' + What + ' (' + Script + ' ' + Args + ')');
    try
      if ExecAndLogOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
          '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\') + Script + '" -Installed ' + Args,
          ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code, @LogComponentOutput) and (Code = 0) then begin
        Log(What + ': done.');
        Exit;
      end;
    except
      Code := -1;
      ComponentOutput := AddPeriod(GetExceptionMessage);
      Log(ComponentOutput);
    end;
    Log(What + ': failed (code ' + IntToStr(Code) + ').');
    if WizardSilent then
      Break;
    repeat
      Choice := TaskDialogMsgBox('Could not set up ' + What + '.',
        'Check your internet connection, then retry. Cancel skips this component.',
        mbError, MB_YESNOCANCEL, ['Retry Download', 'Details'], IDCANCEL);
      if Choice = IDNO then
        MsgBox('Exit code: ' + IntToStr(Code) + NL +
          'Component log: ' + ExpandConstant('{app}\') + LogName + NL + NL + ComponentOutput, mbInformation, MB_OK);
    until Choice <> IDNO;
  until Choice <> IDYES;
  SetupProblems := SetupProblems + '   ' + What + ' (what happened is in ' + LogName + ')' + NL;
end;

procedure InstallVBCable;
var
  Dir, Exe: String;
  Code: Integer;
begin
  Dir := ExpandConstant('{tmp}\vbcable');
  try
    ExtractArchive(ExpandConstant('{tmp}\{#VBCableZip}'), Dir, '', True, nil);
  except
    VBCableProblem := 'VB-CABLE could not be unpacked: ' + AddPeriod(GetExceptionMessage);
    Log(VBCableProblem);
    Exit;
  end;
  Exe := Dir + '\VBCABLE_Setup_x64.exe';
  if not FileExists(Exe) then begin
    VBCableProblem := 'VB-CABLE''s installer was not in the download.';
    Log(VBCableProblem);
    Exit;
  end;
  if VBCableTest then begin
    Log('VBCABLETEST: VB-CABLE was downloaded, checked and unpacked (' + Exe + '); its installer was not started.');
    Exit;
  end;
  WizardForm.StatusLabel.Caption := 'Installing VB-CABLE: click Install Driver in VB-Audio''s window, then close it...';
  if ShellExec('runas', Exe, '', Dir, SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then begin
    VBCableNewlyInstalled := VBCableInstalled;
    if VBCableNewlyInstalled then
      Log('VB-CABLE installed.')
    else
      VBCableProblem := 'VB-CABLE wasn''t installed (VB-Audio''s installer was closed before Install Driver?).';
  end else if Code = 1223 then
    VBCableProblem := 'VB-CABLE wasn''t installed: the administrator permission was declined.'
  else
    VBCableProblem := 'VB-Audio''s installer could not be started: ' + SysErrorMessage(Code);
  if VBCableProblem <> '' then
    Log(VBCableProblem);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Msg: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  if FileExists(ExpandConstant('{app}\tools\uv.exe')) then
    SaveStringToFile(ExpandConstant('{app}\tools\uv-{#UvVer}.ok'), '{#UvSha}', False);
  { RPTTS reads this once on its next start, saves the choice in its settings and deletes the file }
  if FirstInstall and not WizardIsTaskSelected('updatecheck') then
    SaveStringToFile(ExpandConstant('{app}\update_check_choice.txt'), '0', False);
  { VB-CABLE first: it needs a click, and the voice setups below can take a long time }
  if VBCableDownloaded then
    InstallVBCable;
  SetUpEnv('translate', 'translation', '.venv-translate', 'setup_engines.ps1', '-Engine translate',
    'setup_engines.ps1;requirements-translate.txt', 'about 40 MB', 'setup-engines-translate.log');
  SetUpEnv('kokorolang', 'Japanese and Mandarin for Kokoro', '.venv-languages', 'setup_languages.ps1', '',
    'setup_languages.ps1;requirements-languages.txt', 'about 300 MB', 'setup-languages.log');
  SetUpEnv('engines\pocket', 'Pocket TTS', '.venv-pocket', 'setup_engines.ps1', '-Engine pocket',
    'setup_engines.ps1;requirements-pocket.txt', 'about 300 MB', 'setup-engines-pocket.log');
  SetUpEnv('engines\chatterbox', 'Chatterbox', '.venv-chatterbox', 'setup_engines.ps1', '-Engine chatterbox',
    'setup_engines.ps1;requirements-chatterbox.txt', 'about 3 GB', 'setup-engines-chatterbox.log');
  SetUpEnv('engines\qwen3', 'Qwen3-TTS', '.venv-qwen3tts', 'setup_engines.ps1', '-Engine qwen3',
    'setup_engines.ps1;requirements-qwen3tts.txt', 'about 3 GB', 'setup-engines-qwen3.log');
  SetUpEnv('characters', 'character voices', '.venv-rvc', 'setup_rvc.ps1', '',
    'setup_rvc.ps1;requirements-rvc.txt;rvc_worker\setup_models.py', 'about 3 GB', 'setup-characters.log');
  Msg := '';
  if VBCableProblem <> '' then
    Msg := VBCableProblem + ' You can get VB-CABLE later with the Get VB-CABLE shortcut in the RPTTS Start menu folder.' + NL + NL;
  if SetupProblems <> '' then
    Msg := Msg + 'These could not be set up:' + NL + SetupProblems + NL +
      'RPTTS itself is installed and works without them. To try again, check your internet connection and run ' +
      'this installer again, or use the Set up shortcuts in the RPTTS Start menu folder. The logs are in ' +
      ExpandConstant('{app}') + '.';
  if Msg <> '' then
    SuppressibleMsgBox(Msg, mbError, MB_OK, IDOK);
end;

function NeedRestart: Boolean;
begin
  Result := VBCableNewlyInstalled;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    DeleteUserData := (not UninstallSilent) and (MsgBox(
      'Do you also want to delete your downloaded voices, imported character voices and RPTTS settings?' + NL + NL +
      'They are in the models folder of RPTTS and in %APPDATA%\RTTS-Custom. Choose No to keep them for a reinstall.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then begin
    DelTree(ExpandConstant('{app}\models'), True, True, True);
    DelTree(ExpandConstant('{userappdata}\RTTS-Custom'), True, True, True);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
