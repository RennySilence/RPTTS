# Changelog

## RPTTS 0.9.3 (Beta)

- **Translate into Spanish, Korean and Indonesian:** Translate my speech now also does English to Spanish, Korean
  and Indonesian (OPUS-MT by the University of Helsinki, downloaded once when you pick the language), with the
  dictionary, like the other languages. Pocket TTS speaks Korean and Indonesian with voices of their own, Qwen3-TTS
  speaks Korean, eSpeak speaks both, and Kokoro's voices read Indonesian.
- **Models and Languages** (Settings): see every voice model, language pack and voice engine with its size, install
  or uninstall it, and choose whether RPTTS asks before a download.
- **Pick what to install:** the installer offers Full, Lightweight (the voices that run on the processor) and
  Custom, lets you choose the installation folder, and shows progress while it sets up each part.
- **Speech muting rules:** leave out text you mark (for example between brackets) from speech.
- **Dictionary libraries:** keep several dictionaries and switch between them; character profiles remember theirs.
- **Interactive tutorial** (Info & guides): a short tour of the main window and Settings.
- Start and Stop show clearly which one is active, and importing a character voice checks its index file.
- **Experimental: AMD Radeon graphics cards.** Kokoro on the graphics card (DirectML, any recent Radeon), and
  Chatterbox, Qwen3-TTS and character voices with AMD's PyTorch for Windows (Radeon RX 9000 / 7000 series). Not yet
  tested on AMD hardware: see the README. Qwen3-TTS 1.7B int8 is slower than real time on AMD for now (its fast int8
  code is for NVIDIA cards only); use the standard 1.7B or 0.6B there.
- **RPTTS 0.9.3 AMD Experimental**, a separate test download for AMD Radeon owners who want to help test, is published
  as a pre-release beside this one. It installs beside RPTTS (its own folder, settings and shortcuts), offers to copy
  your settings and share your downloaded voices, and never updates itself. Everyone else: use the regular installer.
  RPTTS's update check never offers a pre-release.
- The Settings window fits 1366x768 screens and 1920x1080 at 150 % scaling again (its General page was a few pixels
  too tall, more so on PCs with an AMD card).

## RPTTS 0.9.2 Hotfix 1 (Beta)

- Failed language downloads show **Retry Download** and **Details**. RPTTS shows progress while downloading and
  preparing translation models and while installing Kokoro's Japanese and Mandarin pronunciation dictionaries.
- Optional voice and translation setup runs without console windows, including on a first install. Progress and
  errors appear in the RPTTS installer or in RPTTS. The package downloader uses Windows certificate verification.
  VB-CABLE still opens its own installer and asks for administrator permission.

## RPTTS 0.9.2 (Beta)

- **Translate into German and Arabic:** Translate my speech now does English to German and to Modern Standard
  Arabic (OPUS-MT by the University of Helsinki, CC BY 4.0, downloaded once when you pick the language, about
  290 MB each and about 80 MB after it is prepared on your PC), with the dictionary, like the other languages.
  German is spoken by Qwen3-TTS, Pocket TTS, Piper (Thorsten) and eSpeak; Arabic by Piper (Kareem).
- **Pocket TTS speaks German, Brazilian Portuguese and Russian:** pick one of its voices under Voice > Language.
  German and Portuguese are Kyutai's own models (a native speaker, Jürgen or Rafael, plus the English voices'
  speakers); Russian is the community model Shtorm-PocketTTS-RU by ArtShtorm with six voices made for RPTTS.
  Each model downloads the first time you pick one of its voices (357 / 357 / 438 MB) and runs on the processor
  like English.
- **Audio filters** (new Filters tab): Gas Mask (muffled, as if through a respirator), Robotic (metallic and
  synthetic), Glitch (stutters, dropouts and digital crackle now and then) and Double Voice (a second, lower voice
  speaks along). Tick any of them to combine them, each with its own Amount (1-100). They work with every voice
  engine and character voice, after Output pitch, while the voice streams, on the processor, and cost nothing when
  they are all off. Save Settings and character profiles keep them.
- **Translate keybind:** Settings > Keybinds > Translation lets you pick a key (F1-F12, Insert, Pause ...) that
  turns Translate my speech on and off, also while you play. No key is set until you choose one.
- **Roleplay actions:** tick "Don't speak roleplay actions (*like this*)" (Settings > General) and text between
  asterisks is left out of speech and translation: `*Adjusts her mask.* Good evening.` speaks only "Good
  evening.", and a message that is only actions isn't spoken. Your chat message stays as you typed it.
- **Chat messages survive a click away:** clicking elsewhere (or switching windows) while typing in Roblox chat
  now keeps what you typed. Press / again to carry on with it; Enter speaks the finished message once. Long
  messages are no longer dropped after 90 seconds of typing (only after 90 seconds without a key).
- Open **Info & guides > Help & Support** for audio troubleshooting, the official RPTTS Discord and an optional
  Ko-fi link. RPTTS and all its features remain free.

## RPTTS 0.9.1C (Beta)

- **Fixed model downloads on Windows.** RPTTS now uses Windows' certificate validation for translation and voice
  model downloads, including the Italian translation archive, and for app updates. Windows can retrieve missing
  issuer certificates when needed. RPTTS still checks file sizes and SHA-256 hashes where provided before use.

## RPTTS 0.9.1B (Beta)

- **Translate into Portuguese and Russian:** Translate my speech now does English to Brazilian Portuguese and to
  Russian (OPUS-MT by the University of Helsinki, CC BY 4.0, downloaded once when you pick the language, about 280 MB
  each and about 80 MB after it is prepared on your PC), with the dictionary, like the other languages. Qwen3-TTS,
  eSpeak and Piper speak both (Piper: Faber for Portuguese, Irina and Ruslan for Russian), and so do Kokoro's
  Portuguese voices. Kokoro's other voices read Portuguese and Russian with eSpeak's pronunciation (experimental).
- **Output pitch** (Voice Options): a 1–100 slider adjusts the finished voice up or down an octave in fractional
  semitone steps. Double-click to return to 50 for the original pitch. It keeps the speaking speed and streaming,
  with or without a character voice. Save Settings and character profiles keep your pitch.
- Diagnostics files record each message's output pitch and the processor time it took.
- **Qwen3-TTS 1.7B int8** now includes CUDA kernels for Turing GPUs such as the RTX 2060 (it used to fail to load
  there). The Turing kernel is built and checked, but hasn't been tried on an RTX 2060 yet: if int8 doesn't work on
  your card, use the standard Qwen3-TTS 1.7B. If a graphics card has no compatible kernel, RPTTS now says so and
  points you to the standard 1.7B model.
- The main header shows the RPTTS version below **BETA**. **Info & guides > What's New** shows the release history
  offline, and opens to the current release once after an upgrade.

## RPTTS 0.9.1 (Beta)

The first update after the public beta, from your feedback. Thank you to everyone who tested 0.9.0.

- **Clearer messages when a voice engine can't start.** RPTTS now says what happened in one sentence and what helps:
  the engine isn't set up yet, the voice needs an NVIDIA graphics card this PC doesn't have (said before anything is
  downloaded), a download failed, files are missing or damaged, the disk is full, or the graphics card ran out of
  memory. Technical details and the download links are behind a **Details** button instead of filling the message.
- **Set up button.** When an engine isn't set up, the message has a **Set up** button: RPTTS runs that engine's setup
  in its own window and loads the voice when it is done. The old "Set up PyTorch voices" name is gone everywhere: it
  is **Start menu > RPTTS > Set up voice engines**.
- **Voice engines on this PC** (Info & guides): which voices run on your PC, which aren't set up yet, which are slow
  without an NVIDIA card and which can't run, with Set up buttons. The Voice page says so under the voice engine too.
- **No more surprise messages after switching voices.** A message sent while a voice was loading is now skipped if
  you pick another voice before it is ready (it used to wait and play much later in the new voice), and so is a
  message that waited more than 2 minutes for a voice to load. Messages sent while a voice loads are still spoken by
  it once it is ready.
- **Loading shows its progress:** the status bar shows each step of starting a voice engine and the seconds so far.
- **Italian voices:** Italian is a speaking language now, with eSpeak, Kokoro (Sara, Nicola), Piper (Serena, medium
  and high), Qwen3-TTS's nine speakers and Pocket TTS (Kyutai's Italian model: Giovanni and the English voices'
  speakers, downloaded when you pick one, about 355 MB).
- **Translate into Italian:** Translate my speech now does English to Italian too (OPUS-MT, downloaded once when you
  pick it), with the dictionary, like Japanese, Mandarin and Polish.
- **Japanese with Pocket TTS:** a community Japanese model for Pocket TTS (takuma104's, CC BY 4.0) with ten voices;
  it runs on the processor like Pocket TTS's English (downloaded when you pick a Japanese voice, about 226 MB).
- **Japanese and Mandarin with Kokoro:** Kokoro's five Japanese and eight Mandarin voices, read the way they were
  made (misaki's readings). They need a one-time setup (about 300 MB, on the processor): RPTTS offers a **Set up**
  button the first time you pick one, and it is in **Info & guides > Voice engines on this PC** and the Start menu
  (**Set up Japanese and Mandarin for Kokoro**). Kokoro also reads a message translated into Japanese or Mandarin
  with any of its voices. Hexgrad, Kokoro's author, rates the Mandarin voices as the weakest (little training data).
- **A clearer voice engine setup:** the setup window explains uv's "minor version link" error (os error 448), which
  appears when the installer sets up a voice engine and is harmless (Windows' RedirectionGuard, a protection the
  installer turns on). Python is installed anyway, and the setup carries on as before.
- **A beginner's guide to character voices** in the README: what RVC is and how it differs from a voice engine,
  `.pth` and `.index` files, where voice models come from, importing step by step, pitch and index strength, why the
  voice underneath matters, graphics card or processor, and what to do when something sounds wrong. Also: how to
  record, find, check and share diagnostics when you ask for help.
- Diagnostics files record the RPTTS version, report a message stopped at the length limit with its own timings (they
  showed the previous message's), and keep no Windows user name in the error messages they quote.

## RPTTS 0.9.0 (Beta)

The first public beta of **RPTTS (Roleplay Text-to-speech)**, a custom build of RTTS 1.1.1 for roleplay. It started
as a small project for roleplay, and I hope you enjoy it. See the [README](README.md) for everything below.

- **Character voices (RVC):** import an RVC voice (`.pth` + `.index`) and speak in that character's voice with any
  voice engine; character profiles.
- **Six more voice engines:** Chatterbox Turbo, Chatterbox and Chatterbox Nano, Pocket TTS, Qwen3-TTS 0.6B and 1.7B
  (plus an experimental 1.7B int8), with streaming speech and queued messages.
- **Sound tags with lengths** (`[laugh:long]`), and voices made for RPTTS: Chatterbox voices from Qwen3-TTS's
  speakers, Qwen3-TTS voices from Kokoro, Chatterbox and Orpheus, and sound-tag recordings for Qwen3-TTS.
- **Speaking tones** for Qwen3-TTS 1.7B.
- **Translate my speech:** English into Japanese, Mandarin or Polish, on your PC, with a dictionary.
- **Resource Protection:** a notice when the graphics card stays overloaded during play.
- **Diagnostics** (off by default, local, never your messages).
- **A new look** (Midnight theme, RPTTS mark) and a new installer: transparency page, optional voice engine setup,
  optional VB-CABLE download from VB-Audio, and updates from github.com/RennySilence/RPTTS (checked by SHA-256).
- **No data collection:** RTTS's optional anonymous voice statistics are removed in RPTTS.
- **Licences:** `THIRD_PARTY_LICENSES.txt` lists everything packed into RPTTS.exe, each with its licence in full and
  where its source code is.

The entries below are the original RTTS's.

## 1.1.1

- The GitHub account moved from CepsiPola to **RobloxTTS**. RTTS now checks **github.com/RobloxTTS/RTTS** for updates. That is the only official download page.

## 1.1.0

**New look**
- RTTS has a new retro design: raised grey buttons, sunken text boxes, etched group boxes, a red Start button, block progress bars, and the Space Mono font (it comes with RTTS, so nothing needs installing).
- New pixel icon for the app, the taskbar, the desktop shortcut and the installer, and new artwork in the installer. Updating refreshes the shortcut icons right away.

**New: colour themes**
- Settings > Appearance has 7 themes: Classic, Midnight, Ocean, Grape, Bubblegum, Terminal and Amber. Click one to switch right away.
- **Match Windows** uses Classic or Midnight to follow Windows' light or dark mode.
- **Custom** lets you pick any colour for the Start button, the sliders, headings and highlights, on a light or dark base.
- If you used the Light or Dark theme before, you get Classic or Midnight.

**New: 8 more languages**
- The voice can now speak Spanish, French, Portuguese (Brazil), German, Hindi, Russian, Arabic and Chinese. Pick one under Voice > Language in the main window.
- Only the models and voices that speak the chosen language are listed, and RTTS tells you which models can't speak it (for example, ⚡ Orpheus is English only).
- New Piper voices: Davefx and Ald (Spanish), Daniela (Spanish, high quality), Siwis and Tom (French), Faber (Portuguese), Kerstin and Thorsten (German), Priyamvada and Pratham (Hindi), Irina and Ruslan (Russian), Kareem (Arabic) and Huayan (Chinese). Kokoro adds Spanish, French, Portuguese and Hindi voices from its existing voice pack.
- RTTS itself (buttons, settings and messages) is translated into the same languages. It follows Windows' language, or pick one in Settings > General > Language.
- Typing with a Russian, Arabic, Hindi or other non-Latin keyboard layout now works: RTTS used to read those keys as English letters. Chinese typed with an input method like Pinyin can't be read, so paste it with Ctrl+V.

## 1.0.1

**New: optional anonymous voice stats**
- The installer has a new box, **unticked** by default: "Send anonymous stats about which voice I use".
- You can turn it on or off anytime in Settings > General > About and updates. Updates never change your choice.
- When it's on, pressing Start sends only which voice you use (for example "kokoro / af_heart"), once per voice each time you open RTTS. It never sends what you type, your Roblox username, or anything that identifies you or your PC. See [Privacy](README.md#privacy).

## 1.0.0

The first public release.

**Voices**
- Speaks what you type in Roblox chat through VB-Cable, so Roblox voice chat hears it as your microphone.
- Every voice runs on your own PC: eSpeak (built in), Piper Low / Medium / High, Kokoro Faster / Best, and ⚡ Orpheus.
- ⚡ Orpheus is the most realistic voice. It's a large model (3B parameters), so RTTS warns you and checks your PC before its first download.

**App**
- Start (F6) and Stop (F7) keys, which you can change in Settings > Keybinds. RTTS warns you if you pick a key Roblox already uses.
- Options to only work while Roblox is the active window, also play the voice on your speakers, and let a new message stop the one that is playing.
- Experimental option to skip emojis instead of reading them out.
- Light, dark or match-Windows theme.
- Checks GitHub for a new version every time it starts and asks if you want to update, or updates by itself if you turn on automatic updates.
- Settings > About and updates shows your version, with buttons to check for updates and open the GitHub page.

**Installer**
- Checks for VB-Cable and helps you install it.
- Lets you pick voices to download during the install.
- Installing a new version over an old one keeps your voices and settings.
- When you uninstall, it asks before deleting downloaded voices and settings.
