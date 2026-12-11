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
; Edition (make_installer.ps1 -Edition amd-experimental, a test build for the AMD volunteers): the same RPTTS code,
; with the edition in its name, the update tick hidden (the exe doesn't update itself) and, on an AMD PC, the AMD
; parts ticked to start with. AppDisplay already holds the edition's name ("0.9.3 AMD Experimental").
; Session 41: an edition installs BESIDE the public RPTTS: its own AppId (so its own uninstall entry and update
; detection), folder, Start menu folder, desktop shortcut and data folder (EditionData = build_exe.ps1's Data, read by
; RTTS.py from the exe). Each installer refuses the other's folder (install_dir.iss, OtherGuid). NEVER change either
; GUID.
#define PublicGuid "0CC414E4-72BC-4C66-AC51-ED5AF8433D29"
#define EditionGuid "377B3B3C-3B87-477F-B3DB-9BE79FF8033F"
#ifdef Edition
  #define AppGuid EditionGuid
  #define OtherGuid PublicGuid
  #define AppShort "RPTTS AMD Experimental"
  #define DirName "RPTTS-AMD"
  #define DataName "RPTTS-AMD"
#else
  #define AppGuid PublicGuid
  #define OtherGuid EditionGuid
  #define AppShort "RPTTS"
  #define DirName "RPTTS"
  #define DataName "RTTS-Custom"
#endif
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
AppName={#AppShort}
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
DefaultDirName={autopf}\{#DirName}
; session 35: the folder page shows on every interactive install (before the components). A first install can pick
; any folder (installer\install_dir.iss checks it); an existing install keeps its folder (shown, locked), so an
; update never splits RPTTS between two folders. DirExistsWarning is our own (InstallDirWarning).
DisableDirPage=no
UsePreviousAppDir=yes
DirExistsWarning=no
DefaultGroupName={#AppShort}
DisableProgramGroupPage=yes
DisableWelcomePage=no
LicenseFile=LICENSE
; the transparency page: who made RPTTS, what Setup does, what happens to your data
InfoBeforeFile=installer\before-you-install.rtf
OutputDir=installer_output
OutputBaseFilename={#SetupName}
SetupIconFile=rptts.ico
UninstallDisplayIcon={app}\RPTTS.exe
#ifdef Edition
UninstallDisplayName=RPTTS {#AppDisplay} (Beta)
#else
UninstallDisplayName=RPTTS (Beta)
#endif
; Tells Windows to reload icons when Setup finishes, so an update that changes the icon shows it right away
ChangesAssociations=yes
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dynamic
; session 34: room for the Components page's details panel (what each part is, its hardware and sizes)
WizardSizePercent=120,140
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
SelectComponentsLabel2=RPTTS works on its own with its built-in voices. Pick the voice engines to set up now: click one to see what it does, the hardware it needs and its sizes. You can install or uninstall engines later in RPTTS (Settings > Models and Languages).
FinishedLabel=Setup has finished installing [name] on your computer.%n%nTo get started: in RPTTS, set Output device to CABLE Input. In Roblox, set your microphone to CABLE Output. Press Start (F6) and type in chat. The README (in the Start menu) explains the rest.%n%nIf you enjoy RPTTS, please also support the original RTTS project on GitHub: github.com/RobloxTTS/RTTS
FinishedLabelNoIcons=Setup has finished installing [name] on your computer.%n%nTo get started: in RPTTS, set Output device to CABLE Input. In Roblox, set your microphone to CABLE Output. Press Start (F6) and type in chat.%n%nIf you enjoy RPTTS, please also support the original RTTS project on GitHub: github.com/RobloxTTS/RTTS
#ifdef Edition
WelcomeLabel1=Welcome to the [name/ver] Setup Wizard
WelcomeLabel2=This will install [name/ver] on your computer: a TEST BUILD for the volunteers who test RPTTS on AMD Radeon graphics cards. It has everything the public RPTTS has, plus the experimental AMD parts, which haven't been tested on AMD hardware before.%n%nIt installs BESIDE your RPTTS, with its own folder, settings, shortcuts and uninstaller: your RPTTS stays as it is. On its first start it offers to copy your RPTTS settings and to share your downloaded voices without using more space.%n%nThis test build doesn't check for updates or update itself. When the test ends, uninstall it (Settings > Apps, "RPTTS AMD Experimental").%n%nThe tester guide you got with this file explains which parts to tick, what to try and how to send a report.
#endif
FinishedRestartLabel=VB-CABLE was installed. Windows needs to restart before Roblox can use the virtual microphone. Would you like to restart now?

[Types]
; session 34: Full / Lightweight / Custom ("recommended" is gone: an existing install keeps the parts it has, see
; KeepInstalledParts). InitializeWizard picks Lightweight on a first install when no NVIDIA graphics card is found.
Name: "full"; Description: "Full: every voice engine and character voices (best with an NVIDIA graphics card)"
Name: "light"; Description: "Lightweight: the voice engines that run on the processor (any PC)"
Name: "custom"; Description: "Custom: choose each part"; Flags: iscustom

[Components]
Name: "app"; Description: "RPTTS with its built-in voices (Kokoro, Piper, eSpeak, Orpheus)"; Types: full light custom; Flags: fixed
; sizes: the environment setup_rvc.ps1 / setup_engines.ps1 make (uv copies every file into each one) + Python
Name: "characters"; Description: "Character voices (RVC) - NVIDIA recommended"; Types: full; ExtraDiskSpaceRequired: 4900000000
Name: "engines"; Description: "Voice engines"; Types: full light
Name: "engines\chatterbox"; Description: "Chatterbox: expressive, with sound tags - NVIDIA recommended"; Types: full; ExtraDiskSpaceRequired: 4600000000
Name: "engines\pocket"; Description: "Pocket TTS: light, several languages - any PC"; Types: full light; ExtraDiskSpaceRequired: 700000000
Name: "engines\qwen3"; Description: "Qwen3-TTS: the most natural voices, tones - NVIDIA only"; Types: full; ExtraDiskSpaceRequired: 4600000000
Name: "translate"; Description: "Translate my speech (English to 11 languages) - any PC"; Types: full light; ExtraDiskSpaceRequired: 150000000
; RPTTS 0.9.1: Kokoro's Japanese and Mandarin reader (setup_languages.ps1: misaki and its dictionaries, no PyTorch)
Name: "kokorolang"; Description: "Japanese and Mandarin for Kokoro - any PC"; Types: full light; ExtraDiskSpaceRequired: 450000000
; session 39 (experimental): the AMD builds (setup_amd.ps1, one run for every ticked part so AMD's ROCm runtime downloads
; once). Shown only on a PC with an AMD Radeon card and no NVIDIA card, the ROCm ones only for a card AMD's Windows
; PyTorch supports (AmdRocmName); no setup type ticks them. Sizes = rptts_models.ENGINES (models_check compares).
Name: "amd"; Description: "Experimental: AMD graphics card"; Check: AmdShown
Name: "amd\kokoro"; Description: "Kokoro on the graphics card (DirectML) - any AMD Radeon card"; ExtraDiskSpaceRequired: 180000000; Check: AmdShown
Name: "amd\rvc"; Description: "Character voices for AMD (ROCm) - Radeon RX 9000 / 7000"; ExtraDiskSpaceRequired: 5400000000; Check: AmdRocmShown
Name: "amd\chatterbox"; Description: "Chatterbox for AMD (ROCm) - Radeon RX 9000 / 7000"; ExtraDiskSpaceRequired: 5400000000; Check: AmdRocmShown
Name: "amd\qwen3"; Description: "Qwen3-TTS for AMD (ROCm) - Radeon RX 9000 / 7000"; ExtraDiskSpaceRequired: 5300000000; Check: AmdRocmShown

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
; First install only (later, Settings decides). Only an unticked box is passed on (CurStepChanged).
Name: "updatecheck"; Description: "Check GitHub for a new RPTTS version when RPTTS starts (it asks before installing)"; GroupDescription: "Updates:"; Check: ShowUpdateTask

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
; session 39 (experimental AMD): Kokoro's DirectML worker and the AMD builds' setup
Source: "ort_worker\*.py"; DestDir: "{app}\ort_worker"; Flags: ignoreversion
Source: "setup_amd.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-amd.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-directml.txt"; DestDir: "{app}"; Flags: ignoreversion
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
  Hash: "{#UvSha}"; ExternalSize: 45000000; Check: UvMissing; Flags: external download extractarchive recursesubdirs ignoreversion; \
  BeforeInstall: NoteStep('Downloading uv {#UvVer} from GitHub (checked by SHA-256), then unpacking it')

[Icons]
Name: "{group}\RPTTS"; Filename: "{app}\RPTTS.exe"; Comment: "Roleplay Text-to-speech (Beta)"
Name: "{group}\RPTTS README"; Filename: "{app}\README.html"; Comment: "What RPTTS is, its voices, VB-CABLE, privacy, links and licences"
Name: "{group}\Set up character voices"; Filename: "{app}\RPTTS.exe"; Parameters: "--components rvc"; \
  Comment: "Sets up character voices (RVC); about 3 GB of downloads the first time"
Name: "{group}\Set up voice engines"; Filename: "{app}\RPTTS.exe"; Parameters: "--components"; \
  Comment: "Sets up Chatterbox, Pocket TTS, Qwen3-TTS or translation; asks which"
Name: "{group}\Set up Japanese and Mandarin for Kokoro"; Filename: "{app}\RPTTS.exe"; Parameters: "--components languages"; \
  Comment: "Sets up the reader Kokoro needs for its Japanese and Mandarin voices; about 300 MB"
Name: "{group}\Check the AMD graphics card (experimental)"; Filename: "{app}\RPTTS.exe"; Parameters: "--amd-check"; \
  Comment: "Tries the AMD builds that are set up and writes a report to send with feedback (no chat text, no paths)"; Check: AmdShown
Name: "{group}\Get VB-CABLE (virtual microphone)"; Filename: "https://vb-audio.com/Cable/"
Name: "{group}\Uninstall {#AppShort}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppShort}"; Filename: "{app}\RPTTS.exe"; Tasks: desktopicon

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
Type: filesandordirs; Name: "{app}\.venv-directml"
Type: filesandordirs; Name: "{app}\.venv-rvc-rocm"
Type: filesandordirs; Name: "{app}\.venv-chatterbox-rocm"
Type: filesandordirs; Name: "{app}\.venv-qwen3tts-rocm"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\uv-cache"
Type: filesandordirs; Name: "{app}\models\rvc_base"
Type: files; Name: "{app}\setup-*.log"
Type: files; Name: "{app}\rptts-setup.lock"
Type: files; Name: "{app}\.venv-*.rptts-setup.pending"
; session 34: what an engine removal in RPTTS couldn't finish deleting
Type: filesandordirs; Name: "{app}\.venv-*.removing"
Type: files; Name: "{app}\update_check_choice.txt"
Type: filesandordirs; Name: "{app}\rvc_worker\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\engines\__pycache__"
Type: filesandordirs; Name: "{app}\tts_worker\kernels\__pycache__"
Type: filesandordirs; Name: "{app}\translate_worker\__pycache__"
Type: filesandordirs; Name: "{app}\g2p_worker\__pycache__"
Type: filesandordirs; Name: "{app}\ort_worker\__pycache__"

[Code]
const
  VBCableKey = 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\VB:VBCABLE {87459874-1236-4469}';
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#AppGuid}}_is1';
  NL = #13#10;

var
  VBCablePage: TInputOptionWizardPage;
  DownloadPage: TDownloadWizardPage;
  InfoNote: TNewStaticText;
  OldComponentsClickCheck, OldTypesChange: TNotifyEvent;
  FirstInstall, HasNvidia, VBCableAtStart, VBCableDownloaded, VBCableNewlyInstalled, DeleteUserData: Boolean;
  { session 39: the graphics cards, found once (component Checks can run before InitializeWizard) }
  CardsFound, WmiNvidia, HasAmd, HasAmdRocm: Boolean;
  UpgradingVersion: Boolean;
  VBCableProblem, SetupProblems, ComponentOutput: String;
  { session 33: progress after the program files (component setups, VB-CABLE) and the details panel }
  DetailsButton: TNewButton;
  DetailsMemo: TNewMemo;
  StepNumber, StepCount: Integer;
  StepTitle, LastProgressWhat: String;
  { session 35: the installation folder page }
  ExistingDir: String;
  FreeLabel, DirNote: TNewStaticText;
  OldDirChange: TNotifyEvent;

#include "installer\install_dir.iss"

{ ---- session 33: the installation details panel ---- }

{ One line in the installation details panel (the newest kept in view; the oldest dropped after 400). }
procedure AddDetail(const S: String);
begin
  if DetailsMemo = nil then
    Exit;
  DetailsMemo.Lines.Add(S);
  while DetailsMemo.Lines.Count > 400 do
    DetailsMemo.Lines.Delete(0);
  SendMessage(DetailsMemo.Handle, $00B6 { EM_LINESCROLL }, 0, DetailsMemo.Lines.Count);
end;

{ Also used as a [Files] BeforeInstall: a note in the details panel and the log }
procedure NoteStep(const S: String);
begin
  Log(S);
  AddDetail(S);
end;

function EnableWindow(hWnd: HWND; bEnable: BOOL): BOOL; external 'EnableWindow@user32.dll stdcall';
function IsWindowEnabled(hWnd: HWND): BOOL; external 'IsWindowEnabled@user32.dll stdcall';

{ Inno's Exec wait disables the wizard window at the Windows level (measured: WizardForm.Enabled still says True), so
  nothing on it can be clicked while a setup runs. Re-enabled from the output callback, the Show details button works;
  Inno keeps Cancel disabled after the files are in, and closing the window is ignored (measured with WM_CLOSE and
  SC_CLOSE while a setup ran: it carried on). }
procedure KeepDetailsClickable;
begin
  if not IsWindowEnabled(WizardForm.Handle) then
    EnableWindow(WizardForm.Handle, True);
end;

procedure DetailsButtonClick(Sender: TObject);
begin
  DetailsMemo.Visible := not DetailsMemo.Visible;
  if DetailsMemo.Visible then
    DetailsButton.Caption := 'Hide &details'
  else
    DetailsButton.Caption := 'Show &details';
end;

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

{ The update tick: first install only; never in a test build (its exe never checks, and the setting stays as it was
  for the public RPTTS installed later) }
function ShowUpdateTask: Boolean;
begin
#ifdef Edition
  Result := False;
#else
  Result := FirstInstall;
#endif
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

{ session 39: a Radeon card AMD's Windows PyTorch (ROCm 10.2.0) supports, by its name or PCI id: the table of
  rptts_gpu.py AMD_NAMES / AMD_DEVICE_IDS and setup_amd.ps1, as plain substrings (Inno has no regular expressions) }
function AmdRocmName(const Name, Pnp: String): Boolean;
var
  U: String;
begin
  U := Uppercase(Name);
  Result := (Pos('RX 9070', U) > 0) or (Pos('R9700', U) > 0) or (Pos('RX 9060', U) > 0) or (Pos('RX 9050', U) > 0) or
    (Pos('R9600', U) > 0) or (Pos('RX 7900', U) > 0) or (Pos('W7900', U) > 0) or (Pos('W7800', U) > 0) or
    (Pos('RX 7800', U) > 0) or (Pos('RX 7700', U) > 0) or (Pos('W7700', U) > 0) or (Pos('V710', U) > 0) or
    (Pos('RX 7600', U) > 0) or (Pos('RX 7650', U) > 0) or (Pos('W7600', U) > 0) or (Pos('W7500', U) > 0) or
    (Pos('780M', U) > 0) or (Pos('760M', U) > 0) or (Pos('740M', U) > 0) or (Pos('890M', U) > 0) or
    (Pos('880M', U) > 0) or (Pos('8060S', U) > 0) or (Pos('8050S', U) > 0) or (Pos('860M', U) > 0) or
    (Pos('840M', U) > 0) or (Pos('820M', U) > 0);
  U := Uppercase(Pnp);
  if (not Result) and (Pos('VEN_1002', U) > 0) then
    Result := (Pos('DEV_7550', U) > 0) or (Pos('DEV_7551', U) > 0) or (Pos('DEV_7590', U) > 0) or
      (Pos('DEV_744C', U) > 0) or (Pos('DEV_747E', U) > 0) or (Pos('DEV_7480', U) > 0);
end;

{ The graphics cards, once: NVIDIA (WmiNvidia), any AMD card (HasAmd), one AMD's Windows PyTorch supports (HasAmdRocm) }
procedure FindCards;
var
  Locator, Service, Items, Item: Variant;
  I: Integer;
  Name, Pnp: String;
begin
  if CardsFound then
    Exit;
  CardsFound := True;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Service.ExecQuery('SELECT Name, PNPDeviceID FROM Win32_VideoController');
    for I := 0 to Items.Count - 1 do begin
      Item := Items.ItemIndex(I);
      Name := Item.Name;
      Pnp := '';
      try
        Pnp := Item.PNPDeviceID;
      except
      end;
      Log('Graphics card: ' + Name);
      if Pos('NVIDIA', Uppercase(Name)) > 0 then
        WmiNvidia := True;
      if (Pos('VEN_1002', Uppercase(Pnp)) > 0) or (Pos('RADEON', Uppercase(Name)) > 0) then begin
        HasAmd := True;
        if AmdRocmName(Name, Pnp) then
          HasAmdRocm := True;
      end;
    end;
  except
    Log('The graphics card query failed: ' + GetExceptionMessage);
  end;
end;

function WmiFindsNvidia: Boolean;
begin
  FindCards;
  Result := WmiNvidia;
end;

{ session 39: the experimental AMD parts are offered on a PC with an AMD card and no NVIDIA card (RPTTS uses an
  NVIDIA card first: rptts_gpu / RTTS.py amd_hardware) }
function AmdShown: Boolean;
begin
  FindCards;
  Result := HasAmd and not (WmiNvidia or NvidiaSmiFound);
end;

function AmdRocmShown: Boolean;
begin
  Result := AmdShown and HasAmdRocm;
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
  { an existing install = the registered folder still has RPTTS.exe (a folder deleted by hand is a new install) }
  if not RegQueryStringValue(HKCU, UninstallKey, 'Inno Setup: App Path', ExistingDir)
    or not FileExists(AddBackslash(ExistingDir) + 'RPTTS.exe') then
    ExistingDir := '';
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

{ ---- session 34: the Components page's details panel and the parts an existing install keeps ---- }

{ The component on line I of the Components list ([Components] order) }
function ComponentAt(const I: Integer): String;
begin
  case I of
    0: Result := 'app';
    1: Result := 'characters';
    2: Result := 'engines';
    3: Result := 'engines\chatterbox';
    4: Result := 'engines\pocket';
    5: Result := 'engines\qwen3';
    6: Result := 'translate';
    7: Result := 'kokorolang';
    8: Result := 'amd';
    9: Result := 'amd\kokoro';
    10: Result := 'amd\rvc';
    11: Result := 'amd\chatterbox';
    12: Result := 'amd\qwen3';
  else
    Result := '';
  end;
end;

function ComponentVenv(const C: String): String;
begin
  Result := '';
  if C = 'characters' then Result := '.venv-rvc'
  else if C = 'engines\chatterbox' then Result := '.venv-chatterbox'
  else if C = 'engines\pocket' then Result := '.venv-pocket'
  else if C = 'engines\qwen3' then Result := '.venv-qwen3tts'
  else if C = 'translate' then Result := '.venv-translate'
  else if C = 'kokorolang' then Result := '.venv-languages'
  else if C = 'amd\kokoro' then Result := '.venv-directml'
  else if C = 'amd\rvc' then Result := '.venv-rvc-rocm'
  else if C = 'amd\chatterbox' then Result := '.venv-chatterbox-rocm'
  else if C = 'amd\qwen3' then Result := '.venv-qwen3tts-rocm';
end;

{ session 39: the AMD part's setup_amd.ps1 -Engine name, '' for the others }
function AmdEngine(const C: String): String;
begin
  Result := '';
  if C = 'amd\kokoro' then Result := 'kokoro'
  else if C = 'amd\rvc' then Result := 'rvc'
  else if C = 'amd\chatterbox' then Result := 'chatterbox'
  else if C = 'amd\qwen3' then Result := 'qwen3';
end;

{ What the part's setup downloads, in MB (the Ready page's estimates) }
function ComponentDownloadMB(const C: String): Integer;
begin
  Result := 0;
  if (C = 'characters') or (C = 'engines\chatterbox') or (C = 'engines\qwen3') then Result := 3000
  else if (C = 'engines\pocket') or (C = 'kokorolang') then Result := 300
  else if C = 'translate' then Result := 40
  { session 39: AMD's ROCm runtime + PyTorch for the card (1.69 GB, once per setup run) + the engine's packages +
    Python (measured in session 40 for gfx1200, each part set up on its own) }
  else if C = 'amd\kokoro' then Result := 60
  else if C = 'amd\rvc' then Result := 1800
  else if C = 'amd\chatterbox' then Result := 1850
  else if C = 'amd\qwen3' then Result := 1900;
end;

function MBText(const MB: Integer): String;
begin
  if MB >= 1000 then
    Result := IntToStr(MB div 1000) + '.' + IntToStr((MB mod 1000) div 100) + ' GB'
  else
    Result := IntToStr(MB) + ' MB';
end;

{ The folder of an existing install (locked on the folder page), else the one picked }
function InstallDir: String;
begin
  if ExistingDir <> '' then
    Result := ExistingDir
  else
    Result := WizardDirValue;
end;

function EnvPresent(const C: String): Boolean;
begin
  Result := (ComponentVenv(C) <> '') and DirExists(AddBackslash(InstallDir) + ComponentVenv(C));
end;

{ About the ticked parts: what setup still downloads for them }
function SelectionText: String;
var
  I, MB, Rocm: Integer;
  C: String;
begin
  MB := 0;
  Rocm := 0;
  for I := 1 to 12 do begin
    C := ComponentAt(I);
    if WizardIsComponentSelected(C) and not EnvPresent(C) and not ((C = 'engines\qwen3') and not HasNvidia) then begin
      MB := MB + ComponentDownloadMB(C);
      if (AmdEngine(C) <> '') and (C <> 'amd\kokoro') then
        Rocm := Rocm + 1;
    end;
  end;
  if Rocm > 1 then
    MB := MB - 1550 * (Rocm - 1);          { (one setup run downloads AMD's ROCm runtime once for all of them;
                                             Qwen3-TTS's Python 3.12 needs its own 340 MB of PyTorch: measured
                                             all three = 2.41 GB, RVC + Chatterbox 1.91 GB, RVC + Qwen3-TTS 2.28 GB) }
  if MB = 0 then
    Result := 'Ticked: nothing to download during setup.'
  else
    Result := 'Ticked: about ' + MBText(MB) + ' to download during setup.';
end;

function ComponentInfo(const C: String): String;
var
  What, Needs, Later: String;
begin
  Later := '';
  if C = 'app' then begin
    What := 'RPTTS itself, with the built-in voices Kokoro, Piper, eSpeak and Orpheus (always installed).';
    Needs := 'Kokoro, Piper and eSpeak run on the processor: any PC';
  end else if C = 'characters' then begin
    What := 'Character voices (RVC): turns any voice into a character''s voice that you import.';
    Needs := 'an NVIDIA graphics card is recommended (slow on the processor)';
  end else if C = 'engines' then begin
    What := 'Voice engines: the programs that make speech. Their voice models download in RPTTS when you first pick one.';
    Needs := 'see each engine';
  end else if C = 'engines\chatterbox' then begin
    What := 'Chatterbox Turbo, Standard and Nano: expressive voices with sound tags such as [laugh].';
    Needs := 'an NVIDIA graphics card is recommended (slow on the processor)';
    Later := 'Voice models download in RPTTS (Turbo 3.0 GB, Nano 1.9 GB).';
  end else if C = 'engines\pocket' then begin
    What := 'Pocket TTS: light voices in English and seven more languages.';
    Needs := 'runs on the processor: any PC';
    Later := 'Each language''s model downloads in RPTTS (about 350 MB).';
  end else if C = 'engines\qwen3' then begin
    What := 'Qwen3-TTS: the most natural voices, with speaking tones.';
    Needs := 'an NVIDIA graphics card (RTX 20 series or newer)';
    if not HasNvidia then
      Needs := Needs + '. None was found on this PC, so it is skipped';
    Later := 'Voice models download in RPTTS (0.6B 2.5 GB, 1.7B 4.5 GB).';
  end else if C = 'translate' then begin
    What := 'Translate my speech: English to Japanese, Mandarin, Korean, Indonesian, Spanish, Polish, Italian, Portuguese, ' +
      'Russian, German or Arabic.';
    Needs := 'runs on the processor: any PC';
    Later := 'Each language''s translation model downloads in RPTTS.';
  end else if C = 'kokorolang' then begin
    What := 'Japanese and Mandarin for Kokoro: its reader for Japanese and Mandarin text.';
    Needs := 'runs on the processor: any PC';
  end else if C = 'amd' then begin
    What := 'Experimental: RPTTS''s voices on this PC''s AMD graphics card instead of the processor. Not yet tested ' +
      'on AMD cards by RPTTS''s author: please report how it goes (Start menu: Check the AMD graphics card).';
    Needs := 'an AMD Radeon card with a recent AMD Software: Adrenalin Edition driver';
  end else if C = 'amd\kokoro' then begin
    What := 'Kokoro Faster and Best on the graphics card through DirectML (Windows'' own machine learning layer).';
    Needs := 'any DirectX 12 graphics card; Kokoro goes back to the processor if it fails';
  end else if C = 'amd\rvc' then begin
    What := 'Character voices (RVC) with PyTorch for AMD''s ROCm.';
    Needs := 'an AMD Radeon RX 9000 or RX 7000 series card (or a Radeon PRO of those families)';
  end else if C = 'amd\chatterbox' then begin
    What := 'Chatterbox Turbo, Standard and Nano with PyTorch for AMD''s ROCm.';
    Needs := 'an AMD Radeon RX 9000 or RX 7000 series card with 8 GB or more';
    Later := 'Voice models download in RPTTS, shared with the NVIDIA build.';
  end else if C = 'amd\qwen3' then begin
    What := 'Qwen3-TTS with PyTorch for AMD''s ROCm. Its 1.7B int8 model runs a slower way on AMD for now (no AMD ' +
      'int8 kernel yet): try the standard 1.7B too.';
    Needs := 'an AMD Radeon RX 9000 or RX 7000 series card with 8 GB or more';
    Later := 'Voice models download in RPTTS, shared with the NVIDIA build.';
  end else begin
    Result := '';
    Exit;
  end;
  Result := What + NL + 'Needs: ' + Needs + '.';
  if ComponentDownloadMB(C) > 0 then
    Result := Result + ' Setup downloads about ' + MBText(ComponentDownloadMB(C)) + '.';
  if Later <> '' then
    Result := Result + ' ' + Later;
  if EnvPresent(C) then
    Result := Result + NL + 'Installed on this PC. Unticking it doesn''t remove it: use Settings > Models and Languages in RPTTS.';
end;

procedure ShowComponentInfo;
var
  S: String;
begin
  if InfoNote = nil then
    Exit;
  S := ComponentInfo(ComponentAt(WizardForm.ComponentsList.ItemIndex));
  if S = '' then begin
    S := 'Click a part to see what it does, the hardware it needs and its sizes. The sizes on the right are the ' +
      'disk space each part needs.';
    if not HasNvidia then
      S := S + NL + 'No NVIDIA graphics card was found: Lightweight fits this PC best.';
  end;
  InfoNote.Caption := S + NL + SelectionText;
end;

procedure ComponentsClick(Sender: TObject);
begin
  ShowComponentInfo;
end;

procedure ComponentsClickCheck(Sender: TObject);
begin
  OldComponentsClickCheck(Sender);       { Inno's own: the disk space line, the type }
  ShowComponentInfo;
end;

procedure TypesChange(Sender: TObject);
begin
  OldTypesChange(Sender);                { Inno's own: ticks the type's parts }
  ShowComponentInfo;
end;

{ An install that is there already keeps the parts it has: the ones whose environment exists are ticked and the
  others not, whatever the earlier setup type was (0.9.1's "Recommended" is gone). So an update never asks to pick
  everything again, and an engine uninstalled in RPTTS stays uninstalled (silent updates included). /TYPE= or
  /COMPONENTS= on the command line win. }
procedure KeepInstalledParts;
var
  I: Integer;
  C, S: String;
begin
  if FirstInstall or (ExistingDir = '') or (ExpandConstant('{param:TYPE|}') <> '')
    or (ExpandConstant('{param:COMPONENTS|}') <> '') then
    Exit;
  S := '';
  for I := 1 to 12 do begin
    C := ComponentAt(I);
    if (ComponentVenv(C) = '') or ((AmdEngine(C) <> '') and not AmdShown) then
      Continue;
    if S <> '' then S := S + ',';
    if EnvPresent(C) then
      S := S + C
    else
      S := S + '!' + C;
  end;
  for I := 0 to WizardForm.TypesCombo.Items.Count - 1 do
    if Pos('Custom', WizardForm.TypesCombo.Items[I]) = 1 then begin
      WizardForm.TypesCombo.ItemIndex := I;
      WizardForm.TypesCombo.OnChange(WizardForm.TypesCombo);
    end;
  WizardSelectComponents(S);
  Log('Existing install in ' + InstallDir + ': keeping its parts (' + S + ')');
end;

#ifdef Edition
{ The AMD volunteers' test build: on an interactive install on a PC with an AMD card (and no NVIDIA card), start
  from Custom with the AMD parts this card can use ticked as well (a first install keeps Lightweight's parts, an
  existing one its own). Not when the command line names a type or components, or once an AMD part is set up. }
procedure SelectAmdTestParts;
var
  I: Integer;
  C, S: String;
begin
  if (not AmdShown) or WizardSilent or (ExpandConstant('{param:TYPE|}') <> '')
    or (ExpandConstant('{param:COMPONENTS|}') <> '') then
    Exit;
  S := '';
  for I := 1 to 12 do begin
    C := ComponentAt(I);
    if AmdEngine(C) = '' then
      Continue;
    if EnvPresent(C) then
      Exit;                              { set up before: the parts it has stay as they are }
    if (C = 'amd\kokoro') or AmdRocmShown then begin
      if S <> '' then S := S + ',';
      S := S + C;
    end;
  end;
  if S = '' then
    Exit;
  for I := 0 to WizardForm.TypesCombo.Items.Count - 1 do
    if Pos('Custom', WizardForm.TypesCombo.Items[I]) = 1 then begin
      WizardForm.TypesCombo.ItemIndex := I;
      WizardForm.TypesCombo.OnChange(WizardForm.TypesCombo);
    end;
  WizardSelectComponents(S);
  Log('AMD test build: ticked ' + S);
end;
#endif

{ session 35: the free space under the folder box, kept up to date while typing }
procedure UpdateFreeSpace;
var
  S: String;
begin
  if FreeLabel = nil then
    Exit;
  S := FreeSpaceText(WizardDirValue);
  if S = '' then
    S := 'Free space: unknown (that drive isn''t available)';
  FreeLabel.Caption := S;
end;

procedure DirChange(Sender: TObject);
begin
  if OldDirChange <> nil then
    OldDirChange(Sender);
  UpdateFreeSpace;
end;

procedure SetUpDirPage;
var
  Top: Integer;
begin
  Top := WizardForm.DirEdit.Top + WizardForm.DirEdit.Height + ScaleY(10);
  FreeLabel := TNewStaticText.Create(WizardForm);
  FreeLabel.Parent := WizardForm.SelectDirPage;
  FreeLabel.Left := WizardForm.DirEdit.Left;
  FreeLabel.Top := Top;
  FreeLabel.Font.Style := [fsBold];
  DirNote := TNewStaticText.Create(WizardForm);
  DirNote.Parent := WizardForm.SelectDirPage;
  DirNote.AutoSize := False;
  DirNote.WordWrap := True;
  DirNote.Left := WizardForm.DirEdit.Left;
  DirNote.Top := Top + ScaleY(24);
  DirNote.Width := WizardForm.DirBrowseButton.Left + WizardForm.DirBrowseButton.Width - WizardForm.DirEdit.Left;
  DirNote.Height := ScaleY(96);
  DirNote.Anchors := [akLeft, akTop, akRight];
  if ExistingDir <> '' then begin
    { an update: the folder stays (voices, engines and imported character voices are there) }
    WizardForm.DirEdit.Text := ExistingDir;
    WizardForm.DirEdit.Enabled := False;
    WizardForm.DirBrowseButton.Enabled := False;
    DirNote.Caption := 'RPTTS is already installed in this folder, so Setup updates it there and keeps your voices, ' +
      'voice engines and settings.' + NL + NL + 'To move RPTTS to another folder or drive: uninstall it first ' +
      '(answer No to keep your settings), then run this installer again and pick the new folder. Downloaded voices ' +
      'stay in the old folder''s models folder: move that folder across to keep them.';
    Log('Existing install in ' + ExistingDir + ': the folder page is locked to it');
  end else
    DirNote.Caption := 'The voice engines and the voices RPTTS downloads go in this folder too, so pick a drive with ' +
      'room for them (the next page shows each part''s size). Your settings stay in %APPDATA%\{#DataName}. ' +
      'The folder path can be at most ' + IntToStr(MaxDirLen) + ' characters long.';
  OldDirChange := WizardForm.DirEdit.OnChange;
  WizardForm.DirEdit.OnChange := @DirChange;
  UpdateFreeSpace;
end;

procedure InitializeWizard;
var
  I, NoteHeight: Integer;
begin
  HasNvidia := NvidiaSmiFound or WmiFindsNvidia;
  VBCableAtStart := VBCableInstalled;
  Log('First install: ' + YesNo(FirstInstall) + '; NVIDIA graphics card: ' + YesNo(HasNvidia) +
    '; AMD graphics card: ' + YesNo(HasAmd) + ' (AMD''s PyTorch supports it: ' + YesNo(HasAmdRocm) + ')' +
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

  { session 34: a details panel under the components list: what the clicked part is, its hardware and sizes }
  NoteHeight := ScaleY(84);
  WizardForm.ComponentsList.Height := WizardForm.ComponentsList.Height - NoteHeight - ScaleY(4);
  InfoNote := TNewStaticText.Create(WizardForm);
  InfoNote.Parent := WizardForm.SelectComponentsPage;
  InfoNote.AutoSize := False;
  InfoNote.WordWrap := True;
  InfoNote.Left := WizardForm.ComponentsList.Left;
  InfoNote.Width := WizardForm.ComponentsList.Width;
  InfoNote.Top := WizardForm.ComponentsList.Top + WizardForm.ComponentsList.Height + ScaleY(4);
  InfoNote.Height := NoteHeight;
  InfoNote.Anchors := [akLeft, akRight, akBottom];
  OldComponentsClickCheck := WizardForm.ComponentsList.OnClickCheck;
  WizardForm.ComponentsList.OnClickCheck := @ComponentsClickCheck;
  WizardForm.ComponentsList.OnClick := @ComponentsClick;
  OldTypesChange := WizardForm.TypesCombo.OnChange;
  WizardForm.TypesCombo.OnChange := @TypesChange;

  { session 33: an optional details panel under the progress bar (the setup output, for troubleshooting) }
  DetailsButton := TNewButton.Create(WizardForm);
  DetailsButton.Parent := WizardForm.InstallingPage;
  DetailsButton.Left := WizardForm.ProgressGauge.Left;
  DetailsButton.Top := WizardForm.ProgressGauge.Top + WizardForm.ProgressGauge.Height + ScaleY(12);
  DetailsButton.Width := ScaleX(110);
  DetailsButton.Height := WizardForm.CancelButton.Height;
  DetailsButton.Caption := 'Show &details';
  DetailsButton.OnClick := @DetailsButtonClick;
  DetailsMemo := TNewMemo.Create(WizardForm);
  DetailsMemo.Parent := WizardForm.InstallingPage;
  DetailsMemo.Left := WizardForm.ProgressGauge.Left;
  DetailsMemo.Top := DetailsButton.Top + DetailsButton.Height + ScaleY(6);
  DetailsMemo.Width := WizardForm.ProgressGauge.Width;
  DetailsMemo.Height := WizardForm.InstallingPage.Height - DetailsMemo.Top;
  DetailsMemo.Anchors := [akLeft, akTop, akRight, akBottom];
  DetailsMemo.ReadOnly := True;
  DetailsMemo.ScrollBars := ssVertical;
  DetailsMemo.WordWrap := True;
  DetailsMemo.Visible := False;

  { no NVIDIA card: start from Light (a first, interactive install that didn't name a type or components) }
  if (not HasNvidia) and FirstInstall and (not WizardSilent)
    and (ExpandConstant('{param:TYPE|}') = '') and (ExpandConstant('{param:COMPONENTS|}') = '') then
    for I := 0 to WizardForm.TypesCombo.Items.Count - 1 do
      if Pos('Light', WizardForm.TypesCombo.Items[I]) = 1 then begin
        WizardForm.TypesCombo.ItemIndex := I;
        WizardForm.TypesCombo.OnChange(WizardForm.TypesCombo);
      end;
  SetUpDirPage;
  KeepInstalledParts;
#ifdef Edition
  SelectAmdTestParts;
#endif
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectComponents then
    ShowComponentInfo;
  if CurPageID = wpSelectDir then
    UpdateFreeSpace;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (VBCablePage <> nil) and (PageID = VBCablePage.ID) and VBCableAtStart;
end;

{ VB-CABLE downloads after Install is clicked (with a progress page), before anything is installed. A failed
  download doesn't stop RPTTS's install. }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  S: String;
begin
  Result := True;
  { session 35: the folder (a new install only: an existing one keeps its folder) }
  if (CurPageID = wpSelectDir) and (ExistingDir = '') then begin
    S := InstallDirProblem(WizardDirValue);
    if S <> '' then begin
      Log('Installation folder refused: ' + WizardDirValue + ': ' + S);
      SuppressibleMsgBox(S, mbError, MB_OK, IDOK);
      Result := False;
      Exit;
    end;
    S := InstallDirWarning(WizardDirValue);
    if (S <> '') and (SuppressibleMsgBox(S, mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES) then begin
      Log('Installation folder not confirmed: ' + WizardDirValue);
      Result := False;
      Exit;
    end;
    Log('Installation folder: ' + WizardDirValue + ' (' + FreeSpaceText(WizardDirValue) + ')');
  end;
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
  AddLine(Envs, EnvLine('amd\kokoro', 'Kokoro on the graphics card (experimental)', '.venv-directml', 'Python and onnxruntime-directml (about 60 MB)'), Space, NewLine);
  AddLine(Envs, EnvLine('amd\rvc', 'Character voices for AMD (experimental)', '.venv-rvc-rocm', 'Python, PyTorch for ROCm from AMD (about 1.7 GB, once for all the AMD parts), RVC libraries'), Space, NewLine);
  AddLine(Envs, EnvLine('amd\chatterbox', 'Chatterbox for AMD (experimental)', '.venv-chatterbox-rocm', 'Python, PyTorch for ROCm from AMD (about 1.7 GB, once for all the AMD parts) and its libraries'), Space, NewLine);
  AddLine(Envs, EnvLine('amd\qwen3', 'Qwen3-TTS for AMD (experimental)', '.venv-qwen3tts-rocm', 'Python, PyTorch for ROCm from AMD (about 1.7 GB, once for all the AMD parts) and its libraries'), Space, NewLine);
  D := '';
  if UvMissing then
    AddLine(D, 'uv {#UvVer} by Astral, which sets up the voice engines (github.com, about 20 MB)', Space, NewLine);
  D := D + Envs;
  if Envs <> '' then
    AddLine(D, '(Python comes from Astral''s server releases.astral.sh, the libraries from PyPI, download.pytorch.org and GitHub.)', Space, NewLine);
  if WizardIsComponentSelected('amd\rvc') or WizardIsComponentSelected('amd\chatterbox') or WizardIsComponentSelected('amd\qwen3') then
    AddLine(D, '(PyTorch for ROCm comes from AMD''s package index, repo.amd.com.)', Space, NewLine);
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

{ ---- session 33: progress display (the details panel is above InitializeWizard) ---- }

{ A moving bar (Running) when the amount of work isn't known, else Position out of 1000 }
procedure ShowGauge(const Running: Boolean; const Position: Integer);
begin
  if Running then
    WizardForm.ProgressGauge.Style := npbstMarquee
  else begin
    WizardForm.ProgressGauge.Style := npbstNormal;
    WizardForm.ProgressGauge.Min := 0;
    WizardForm.ProgressGauge.Max := 1000;
    WizardForm.ProgressGauge.Position := Position;
  end;
end;

{ What the wizard says it is doing: "Chatterbox (2 of 4): <what>" }
procedure ShowStage(const What, Detail: String);
begin
  if StepTitle <> '' then
    WizardForm.StatusLabel.Caption := StepTitle + ': ' + What
  else
    WizardForm.StatusLabel.Caption := What;
  WizardForm.FilenameLabel.Caption := Detail;
end;

{ 1.4 MB, 356 MB, 2.31 GB (decimal units, like the sizes on the Components page) }
function SizeText(const B: Int64): String;
var
  X: Int64;
begin
  if B < 1000000 then
    Result := IntToStr(B div 1000) + ' KB'
  else if B < 100000000 then begin
    X := B div 100000;
    Result := IntToStr(X div 10) + '.' + IntToStr(X mod 10) + ' MB';
  end else if B < 1000000000 then
    Result := IntToStr(B div 1000000) + ' MB'
  else begin
    X := B div 10000000;
    Result := IntToStr(X div 100) + '.' + Copy(IntToStr(100 + X mod 100), 2, 2) + ' GB';
  end;
end;

function TimeLeftText(const Seconds: Int64): String;
begin
  if Seconds < 10 then
    Result := 'a few seconds left'
  else if Seconds < 60 then
    Result := 'about ' + IntToStr(((Seconds + 4) div 5) * 5) + ' seconds left'
  else if Seconds < 3600 then
    Result := 'about ' + IntToStr((Seconds + 59) div 60) + ' min left'
  else
    Result := 'about ' + IntToStr(Seconds div 3600) + ' h ' + IntToStr((Seconds mod 3600 + 59) div 60) + ' min left';
end;

function NextField(var Rest: String): String;
var
  P: Integer;
begin
  P := Pos('|', Rest);
  if P = 0 then begin
    Result := Rest;
    Rest := '';
  end else begin
    Result := Copy(Rest, 1, P - 1);
    Delete(Rest, 1, P);
  end;
end;

{ A progress line from the setup scripts: "@@ <phase>|<done>|<total>|<bytes per second>|<what>" (bytes; -1 = not
  known). A percentage, the time left and the gauge's position only when the total is known; the speed only once
  the script has measured it over a few seconds. }
procedure ShowProgressLine(const S: String);
var
  Rest, Phase, What, Detail: String;
  Done, Total, Speed: Int64;
begin
  Rest := Copy(S, 4, Length(S));
  Phase := NextField(Rest);
  Done := StrToInt64Def(NextField(Rest), -1);
  Total := StrToInt64Def(NextField(Rest), -1);
  Speed := StrToInt64Def(NextField(Rest), -1);
  What := Rest;
  Detail := '';
  if (Total > 0) and (Done >= 0) then begin
    if Done > Total then
      Done := Total;
    Detail := SizeText(Done) + ' of ' + SizeText(Total) + ' (' + IntToStr(Done * 100 div Total) + '%)';
    if Speed > 0 then begin
      Detail := Detail + '  -  ' + SizeText(Speed) + '/s';
      if Done < Total then
        Detail := Detail + '  -  ' + TimeLeftText((Total - Done) div Speed);
    end;
    ShowGauge(False, Done * 1000 div Total);
  end else begin
    if Done >= 0 then
      Detail := SizeText(Done) + ' downloaded so far';
    if (Speed > 0) and (Detail <> '') then
      Detail := Detail + '  -  ' + SizeText(Speed) + '/s';
    ShowGauge(True, 0);
  end;
  ShowStage(What, Detail);
  if What <> LastProgressWhat then begin
    LastProgressWhat := What;
    NoteStep('[' + Phase + '] ' + What);
  end;
end;

procedure LogComponentOutput(const S: String; const Error, FirstLine: Boolean);
begin
  KeepDetailsClickable;
  if Copy(S, 1, 3) = '@@ ' then begin
    ShowProgressLine(S);
    Exit;
  end;
  Log(S);
  AddDetail(S);
  ComponentOutput := ComponentOutput + S + NL;
  if Length(ComponentOutput) > 3000 then
    Delete(ComponentOutput, 1, Length(ComponentOutput) - 3000);
  if Copy(S, 1, 3) = '== ' then begin
    LastProgressWhat := '';
    ShowStage(Copy(S, 4, 180), '');
    ShowGauge(True, 0);
  end;
end;

{ Whether a picked component's environment has to be (re)made: not when its stamp matches, and an update never
  starts one that was never set up. Quiet = don't log (CurStepChanged counts the steps first). }
function EnvNeedsSetup(const Component, What, Venv, Files: String; const Quiet: Boolean): Boolean;
var
  Dir: String;
  Have: AnsiString;
begin
  Result := False;
  if not WizardIsComponentSelected(Component) then
    Exit;
  Dir := ExpandConstant('{app}\') + Venv;
  if FileExists(Dir + '\Scripts\python.exe') and not FileExists(Dir + '.rptts-setup.pending') and
    LoadStringFromFile(Dir + '\rptts-setup.txt', Have) and (Trim(String(Have)) = SetupStamp(Files + ';setup_common.ps1')) then begin
    if not Quiet then
      Log(What + ': already set up, and its setup files are unchanged.');
    Exit;
  end;
  if IsUpdate and not DirExists(Dir) then begin
    if not Quiet then
      Log(What + ': not set up; an update doesn''t start that (run Setup again or use the Start menu).');
    Exit;
  end;
  Result := True;
end;

{ Run a component's setup with a hidden console and report its stages in the wizard. }
procedure RunComponentSetup(const What, Script, Args, Size, LogName: String);
var
  Code, Choice: Integer;
begin
  StepNumber := StepNumber + 1;
  StepTitle := What;
  if StepCount > 1 then
    StepTitle := What + ' (' + IntToStr(StepNumber) + ' of ' + IntToStr(StepCount) + ')';
  repeat
    ComponentOutput := '';
    LastProgressWhat := '';
    ShowStage('Preparing (' + Size + ' the first time)', '');
    ShowGauge(True, 0);
    NoteStep('');
    NoteStep('Setting up ' + What + ' (' + Script + ' ' + Args + ')');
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

procedure SetUpEnv(const Component, What, Venv, Script, Args, Files, Size, LogName: String);
begin
  if EnvNeedsSetup(Component, What, Venv, Files, False) then
    RunComponentSetup(What, Script, Args, Size, LogName);
end;

{ session 39: the files an AMD part's environment stamp is made of (setup_amd.ps1 writes the same) }
function AmdFiles(const C: String): String;
begin
  if C = 'amd\kokoro' then
    Result := 'setup_amd.ps1;requirements-directml.txt'
  else if C = 'amd\rvc' then
    Result := 'setup_amd.ps1;requirements-rvc.txt;requirements-amd.txt;rvc_worker\setup_models.py'
  else if C = 'amd\chatterbox' then
    Result := 'setup_amd.ps1;requirements-chatterbox.txt;requirements-amd.txt'
  else
    Result := 'setup_amd.ps1;requirements-qwen3tts.txt;requirements-amd.txt';
end;

{ session 39: the ticked AMD parts that need setting up, as setup_amd.ps1's -Engine list ('' = none) }
function AmdEnginesToSetUp(const Quiet: Boolean): String;
var
  I: Integer;
  C: String;
begin
  Result := '';
  for I := 9 to 12 do begin
    C := ComponentAt(I);
    if AmdShown and EnvNeedsSetup(C, C, ComponentVenv(C), AmdFiles(C), Quiet) then begin
      if Result <> '' then Result := Result + ',';
      Result := Result + AmdEngine(C);
    end;
  end;
end;

{ session 39: one setup_amd.ps1 run for every ticked AMD part, so AMD's ROCm runtime downloads once (hard links) }
procedure SetUpAmd;
var
  Engines, LogName: String;
begin
  Engines := AmdEnginesToSetUp(False);
  if Engines = '' then
    Exit;
  LogName := Engines;
  StringChangeEx(LogName, ',', '-', True);
  RunComponentSetup('the AMD builds (experimental: ' + Engines + ')', 'setup_amd.ps1', '-Engine ' + Engines,
    'up to about 2.5 GB', 'setup-amd-' + LogName + '.log');
end;

procedure InstallVBCable;
var
  Dir, Exe: String;
  Code: Integer;
begin
  Dir := ExpandConstant('{tmp}\vbcable');
  StepNumber := StepNumber + 1;
  StepTitle := 'VB-CABLE';
  if StepCount > 1 then
    StepTitle := 'VB-CABLE (' + IntToStr(StepNumber) + ' of ' + IntToStr(StepCount) + ')';
  ShowStage('Unpacking VB-Audio''s installer', '');
  ShowGauge(True, 0);
  NoteStep('Unpacking VB-CABLE (' + '{#VBCableZip}' + ')');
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
  ShowStage('Click Install Driver in VB-Audio''s window, then close it',
    'Waiting for VB-Audio''s installer (Windows asks for administrator permission first)');
  NoteStep('Starting VB-Audio''s installer (administrator permission)');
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
    NoteStep(VBCableProblem);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Msg: String;
begin
  if CurStep = ssInstall then
    NoteStep('Installing the RPTTS program files into ' + ExpandConstant('{app}'));
  if CurStep <> ssPostInstall then
    Exit;
  NoteStep('Program files installed.');
  { The gauge would stand full while the setups below run for minutes: count them and show a moving bar instead. }
  StepNumber := 0;
  StepCount := 0;
  if VBCableDownloaded then
    StepCount := StepCount + 1;
  { (the same components and files as the SetUpEnv calls below) }
  if EnvNeedsSetup('translate', '', '.venv-translate', 'setup_engines.ps1;requirements-translate.txt', True) then
    StepCount := StepCount + 1;
  if EnvNeedsSetup('kokorolang', '', '.venv-languages', 'setup_languages.ps1;requirements-languages.txt', True) then
    StepCount := StepCount + 1;
  if EnvNeedsSetup('engines\pocket', '', '.venv-pocket', 'setup_engines.ps1;requirements-pocket.txt', True) then
    StepCount := StepCount + 1;
  if EnvNeedsSetup('engines\chatterbox', '', '.venv-chatterbox', 'setup_engines.ps1;requirements-chatterbox.txt', True) then
    StepCount := StepCount + 1;
  if EnvNeedsSetup('engines\qwen3', '', '.venv-qwen3tts', 'setup_engines.ps1;requirements-qwen3tts.txt', True) then
    StepCount := StepCount + 1;
  if EnvNeedsSetup('characters', '', '.venv-rvc', 'setup_rvc.ps1;requirements-rvc.txt;rvc_worker\setup_models.py', True) then
    StepCount := StepCount + 1;
  if AmdEnginesToSetUp(True) <> '' then
    StepCount := StepCount + 1;
  if StepCount > 0 then begin
    StepTitle := '';
    ShowStage('Setting up the parts you picked (' + IntToStr(StepCount) + ' to go)', '');
    ShowGauge(True, 0);
  end;
  if FileExists(ExpandConstant('{app}\tools\uv.exe')) then
    SaveStringToFile(ExpandConstant('{app}\tools\uv-{#UvVer}.ok'), '{#UvSha}', False);
  { RPTTS reads this once on its next start, saves the choice in its settings and deletes the file }
#ifndef Edition
  if FirstInstall and not WizardIsTaskSelected('updatecheck') then
    SaveStringToFile(ExpandConstant('{app}\update_check_choice.txt'), '0', False);
#endif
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
  SetUpAmd;
  StepTitle := '';
  ShowStage('Finishing installation...', '');
  ShowGauge(False, 1000);
  NoteStep('All steps finished.');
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

{ session 41: what the edition's uninstaller adds (the public RPTTS beside it is never touched) }
function UninstallNote: String;
begin
#ifdef Edition
  Result := NL + NL + 'Your public RPTTS is not touched either way: voices shared with it stay there.';
#else
  Result := '';
#endif
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    DeleteUserData := (not UninstallSilent) and (MsgBox(
      'Do you also want to delete your downloaded voices, imported character voices and RPTTS settings?' + NL + NL +
      'They are in the models folder of {#AppShort} and in %APPDATA%\{#DataName}. Choose No to keep them for a ' +
      'reinstall.' + UninstallNote,
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then begin
    DelTree(ExpandConstant('{app}\models'), True, True, True);
    DelTree(ExpandConstant('{userappdata}\{#DataName}'), True, True, True);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
