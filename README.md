# RPTTS · Roleplay Text-to-speech (Beta)

**Type in Roblox chat, and RPTTS says it out loud in voice chat, optionally in a character's voice.** Every voice
runs on your own PC: no account, no API key, no data collection.

RPTTS started as a small project for roleplay, and I hope you enjoy it.

It is a custom build of [RTTS (Roblox Text-to-Speech)](https://github.com/RobloxTTS/RTTS). If you like RPTTS,
please support the original project too: star it, report bugs or contribute on GitHub.

<p align="center"><img src="docs/images/rptts-beta.png" alt="The RPTTS window: voice engine, speaker, voice options, Translate my speech into Polish, and Start / Stop" width="620"></p>

<p align="center">
  <a href="https://github.com/RennySilence/RPTTS/releases/latest"><b>Download RPTTS</b></a> ·
  <a href="#install">How to install</a> ·
  <a href="#the-voices">The voices</a> ·
  <a href="#your-data-no-data-collection">Privacy</a> ·
  <a href="https://github.com/RennySilence/RPTTS/issues">Report a problem</a>
</p>

> [!NOTE]
> **RPTTS is a beta.** Expect bugs and rough edges, and please report them on the
> [Issues](https://github.com/RennySilence/RPTTS/issues) page. RPTTS is Windows only (10 or 11, 64-bit).

**New in 0.9.3:** Spanish, Korean and Indonesian translation, Models and Languages (install or remove any voice,
language or voice engine), a choice of what to install, speech muting rules, dictionary libraries, an interactive
tutorial and experimental AMD Radeon support. See the [changelog](CHANGELOG.md#rptts-093-beta).

> [!IMPORTANT]
> **Two downloads, for two audiences.** Everyone should install **RPTTS** (`RPTTS-Setup-<version>.exe`, the
> [latest release](https://github.com/RennySilence/RPTTS/releases/latest)). **RPTTS AMD Experimental**
> (`RPTTS-Setup-<version>-AMD-Experimental.exe`, marked *Pre-release* on the
> [Releases](https://github.com/RennySilence/RPTTS/releases) page) is a test build for owners of an AMD Radeon
> graphics card who want to help test it: see [Testing on AMD graphics cards](#testing-on-amd-graphics-cards).

## Contents

- [What RPTTS adds to RTTS](#what-rptts-adds-to-rtts)
- [Transparency](#transparency): [built on RTTS](#built-on-rtts), [made with AI assistance](#made-with-ai-assistance),
  [your data](#your-data-no-data-collection), [when RPTTS uses the internet](#when-rptts-uses-the-internet)
- [Install](#install), [Testing on AMD graphics cards](#testing-on-amd-graphics-cards), [VB-CABLE](#vb-cable-the-virtual-microphone), [Getting started](#getting-started)
- [The voices](#the-voices), [Character voices](#character-voices-rvc), [Translate my speech](#translate-my-speech),
  [Output pitch](#output-pitch), [Audio filters](#audio-filters), [Roleplay chat](#roleplay-chat)
- [Updating](#updating), [Uninstalling](#uninstalling), [Where RPTTS keeps things](#where-rptts-keeps-things)
- [Help & Support](#help--support), [Reporting a problem](#reporting-a-problem), [FAQ](#faq), [Known limitations](#known-limitations-beta), [Links and licences](#links-and-licences),
  [Build it yourself](#build-it-yourself), [Credits](#credits)

## What RPTTS adds to RTTS

RTTS reads what you type in Roblox chat and speaks it through [VB-CABLE](#vb-cable-the-virtual-microphone), a
virtual microphone, with voices that run on your PC (eSpeak, Piper, Kokoro and Orpheus). RPTTS keeps all of that and
adds, for roleplay:

- **Character voices (RVC):** import an RVC voice model (`.pth` + `.index`) and everything you say comes out in that
  character's voice, with any voice engine. Character profiles save each character's base voice, speed and pitch.
- **Six more voice engines:** Chatterbox Turbo, Chatterbox and Chatterbox Nano (expressive, with sound tags like
  `[laugh]` and `[sigh]`), Pocket TTS (runs on the processor) and Qwen3-TTS 0.6B and 1.7B (the most natural voices).
- **Sound tags and lengths:** `[laugh]`, `[sigh]`, `[cough]` and more, also with lengths like `[laugh:long]`. The
  Tags guide (**Info & guides > Tags and expressions**) lists what each voice engine understands; click a tag there to
  try it.
- **Speaking tones** for Qwen3-TTS 1.7B (Voice Options > Tone), such as soft-spoken, playful or serious.
- **Translate my speech:** type in English and your listeners hear Japanese, Mandarin, Polish, Italian, Portuguese,
  Russian, German or Arabic, translated on your PC. A dictionary keeps names and words the way you want them.
- **Output pitch** (Voice Options): raise or lower the finished voice, with any voice engine, with or without a
  character voice.
- **Resource Protection:** a small notice if the graphics card stays overloaded while you play, with a lighter voice
  to switch to. It never takes the keyboard from the game.
- **Smoother speech:** voices speak while the rest of the sentence is still being made, and the next message is made
  while the previous one plays.
- **A new look:** the Midnight theme and the RPTTS mark, with every RTTS colour theme still in Settings > Appearance.
- **Diagnostics** (off unless you turn them on): local files that record how long each message took and how busy the
  graphics card and memory were, to help find slowdowns. They never contain your messages.

<p align="center"><img src="docs/images/rptts-appearance.png" alt="Settings > Appearance: the colour themes and a custom colour wheel" width="560"></p>

## Transparency

### Built on RTTS

RPTTS is a custom build of [RTTS](https://github.com/RobloxTTS/RTTS) by the RTTS contributors, an open-source
project under the MIT licence. RPTTS keeps RTTS's [licence](LICENSE) and credits, and is **not made or endorsed by
the RTTS team**. Please support the original project: star it, report bugs or contribute.

### Made with AI assistance

The majority of the work on RPTTS (its code, tests, documentation and installer) was done with the help of AI coding
assistants: [Claude Code](https://claude.com/claude-code) by Anthropic and [Codex](https://openai.com/codex/) by
OpenAI. RTTS itself was also made with heavy use of AI (mostly Claude). The full source is in this repository, so
anyone can check how it works.

The voices are AI speech models too, except eSpeak, a classic robotic voice. They only turn your text into speech:
nothing rewrites or replies to what you type (translation, if you turn it on, translates it and nothing else).

### Your data: no data collection

- **No account, no ads, no analytics, no telemetry.** RPTTS never sends what you type, your voice, your Roblox name or
  anything about your PC to me or to anyone else. (The original RTTS has optional anonymous voice statistics; RPTTS
  removed them, so they can't be turned on.)
- **Everything is made on your PC:** speech, translation and character voices.
- **The keyboard:** while RPTTS is started (Start, F6), it reads your keyboard to catch the chat messages you type,
  by default only while Roblox is the active window. Keystrokes are never saved or sent.
- **Your settings stay on your PC**, in `%APPDATA%\RTTS-Custom` (RPTTS keeps the folder name of its earlier name,
  RTTS Custom): settings, character profiles, dictionaries and logs. Diagnostics are off unless you turn them on;
  they are local files that never contain your messages, device names or file paths.
- **The original RTTS:** if it is installed, RPTTS's first start copies its settings once (voice, keys, look). The
  original is only read, never changed. Its update and statistics choices are not copied.
- **Helper programs** (the voice engines, Orpheus's llama.cpp server, the translator) run on your PC as separate
  processes that RPTTS starts and stops. llama.cpp only accepts connections from your own PC.

### When RPTTS uses the internet

Only for the things in this table. Every download is pinned to one version and checked (SHA-256) before it is used.

| What | Where it connects | When |
|---|---|---|
| Update check | `api.github.com` | When RPTTS starts, if **Check for updates when RPTTS starts** is on (the default; you can turn it off in the installer or in Settings). GitHub sees your IP address and the RPTTS version, as with any website. |
| Update download | `github.com` (release files) | Only after you agree to an update, or automatically if you turn on **Install updates automatically**. It only runs if its size and checksum match what GitHub lists. |
| Voices | `huggingface.co`, `github.com` | The first time you pick a voice that isn't downloaded yet. |
| Translation models | `huggingface.co` (Japanese), `object.pouta.csc.fi` (University of Helsinki: Mandarin, Polish, Italian) | The first time you turn on translation into that language. |
| Voice engine setup | `github.com` (uv, Chatterbox's source code), `releases.astral.sh` (Python), `pypi.org` and `files.pythonhosted.org` (Python libraries, also Kokoro's Japanese and Mandarin reader), `download.pytorch.org` (PyTorch), `huggingface.co` (RVC base models) | During installation, for the parts you pick, or when you run a **Set up** shortcut or button. |
| VB-CABLE | `download.vb-audio.com` | Only if you choose to install it in the installer. |

Nothing else. RPTTS doesn't contact the original RTTS project or any server of mine.

## Install

1. **Download** `RPTTS-Setup-<version>.exe` from the [latest release](https://github.com/RennySilence/RPTTS/releases/latest)
   (not the AMD Experimental pre-release, unless you are [testing on an AMD card](#testing-on-amd-graphics-cards)).
   GitHub is the only official download (see [Only download RPTTS from here](#only-download-rptts-from-here)).
2. **Check it (optional):** the release page lists the file's SHA-256 checksum. In PowerShell, in your Downloads
   folder, run `Get-FileHash RPTTS-Setup-<version>.exe` and compare.
3. **Run it.** Windows may say "Windows protected your PC", because the installer isn't code-signed: click
   **More info**, then **Run anyway**.

The installer:

- shows what RPTTS is, who made it, what it does and how your data is used, before anything is installed;
- installs RPTTS for your Windows account only, **without administrator rights**, in
  `%LOCALAPPDATA%\Programs\RPTTS` (or a folder you choose), with Start menu shortcuts and, if you tick it, a desktop
  shortcut;
- lets you pick the extra voices to set up now. The installer shows each component's progress:

  | Part | Downloads during setup | Disk space |
  |---|---|---|
  | Character voices (RVC) | about 3 GB | about 4.9 GB |
  | Chatterbox Turbo, Chatterbox, Chatterbox Nano | about 3 GB | about 4.6 GB |
  | Pocket TTS | about 300 MB | about 700 MB |
  | Qwen3-TTS 0.6B and 1.7B (NVIDIA only) | about 3 GB | about 4.6 GB |
  | Translate my speech | about 40 MB | about 150 MB |
  | Japanese and Mandarin for Kokoro | about 300 MB | about 450 MB |

  **Full** sets up every part; **Lightweight** (picked for you when no NVIDIA graphics card is found) sets up only
  what runs on the processor: Pocket TTS, translation and Kokoro's Japanese and Mandarin; **Custom** lets you tick
  each part. Click a part to see what it does, the hardware it needs and its sizes. The voices themselves download in
  RPTTS the first time you pick one. You can install or uninstall any part later in RPTTS (**Settings > Models and
  Languages > Show: Voice engines**). Running the installer again (or an update) keeps the parts you have;
- downloads [uv](https://github.com/astral-sh/uv) by Astral (about 20 MB, checked by SHA-256), which sets up the
  voice engines with a Python of their own (your PC doesn't need Python);
- offers to download and install [VB-CABLE](#vb-cable-the-virtual-microphone) now, or later;
- lets you turn off the update check;
- adds nothing that runs when Windows starts, and changes nothing else on your PC. It writes a log to your Temp folder
  (`Setup Log <date>.txt`).

To set up a part later without the installer, use the **Set up character voices**, **Set up voice engines** or
**Set up Japanese and Mandarin for Kokoro** shortcut in the RPTTS Start menu folder.

Translation models and Kokoro's pronunciation dictionaries are separate downloads. If either installation fails,
click **Retry Download**. **Details** shows the error and setup output. Translation shows download progress and a
preparation step. Kokoro's reader shows its current download or installation step. You can reopen component
progress from **Info & guides > Voice engines on this PC**.

## Testing on AMD graphics cards

RPTTS 0.9.3 can run its voices on AMD Radeon graphics cards, but this hasn't been tried on AMD hardware yet. **RPTTS
AMD Experimental** is a separate test build for volunteers with a Radeon card (RX 9000 / RX 7000 series for every
voice engine; Kokoro on any recent Radeon):

- It is published as a **pre-release** (`RPTTS-Setup-<version>-AMD-Experimental.exe`): it is never "Latest", and no
  RPTTS ever offers it as an update.
- It has everything RPTTS has, plus the AMD parts ticked for you on a PC with an AMD card. "AMD Experimental" follows
  its version number everywhere.
- It **installs beside RPTTS**, never over it: its own folder (`RPTTS-AMD`), settings (`%APPDATA%\RPTTS-AMD`), Start
  menu folder, desktop shortcut and uninstall entry. On its first start it offers to copy your settings, profiles and
  dictionaries and to share your downloaded voice models (no extra disk space). Run one RPTTS at a time.
- It **doesn't check for updates**. When the test ends, uninstall it; your RPTTS stays as it is.

Read the [AMD tester guide](docs/amd-testers.md) first: what to try, the AMD check (Start menu > RPTTS AMD
Experimental > Check the AMD graphics card) and what to send back. If you don't have an AMD card, or just want to use
RPTTS, install the regular RPTTS: it includes the same experimental AMD support, without the test build's extras.

## VB-CABLE: the virtual microphone

[VB-CABLE](https://vb-audio.com/Cable/) is a free virtual audio cable for Windows by VB-Audio Software. It adds two
sound devices: whatever plays into **CABLE Input** comes out of **CABLE Output** as if it were a microphone. RPTTS
plays its speech into CABLE Input, and Roblox uses CABLE Output as your microphone. Without it (or another virtual
cable), Roblox can't hear RPTTS.

VB-CABLE is **donationware**, a separate product from RPTTS: it is free to use, and VB-Audio asks you to support them
with a donation if you can. Bundling it with another program needs a licence from VB-Audio, so RPTTS doesn't
include it.
Instead, the installer can download VB-Audio's own package from their server (`download.vb-audio.com`, checked by
SHA-256) and open VB-Audio's installer, where you click **Install Driver**. Windows asks for administrator permission,
and you may need to restart your PC.

To install it yourself instead: download it from [vb-audio.com/Cable](https://vb-audio.com/Cable/), unzip it, run
`VBCABLE_Setup_x64.exe` as administrator, click **Install Driver**, and restart your PC when it asks. The RPTTS Start
menu folder has a **Get VB-CABLE** shortcut to that page.

## Getting started

Voice chat has to be turned on for your Roblox account.

1. In RPTTS, set the **Output device** to **CABLE Input** (the **Change output** button).
2. In Roblox, press Esc, go to **Settings**, and set **Input Device** to **CABLE Output (VB-Audio Virtual Cable)**.

   <p align="center"><img src="docs/images/howto-3-input-device.png" alt="Roblox settings with Input Device set to CABLE Output" width="480"></p>

3. Come off mute in Roblox: click the microphone at the top left so it isn't crossed out.

   <p align="center"><img src="docs/images/howto-1-unmute.png" alt="The microphone button at the top left in Roblox" width="440"></p>

4. In RPTTS, press **Start (F6)**. Press **Stop (F7)** when you're done (you can change both keys in Settings).
5. Type in chat: press `/`, type your message and press Enter. It shows in chat as normal, and RPTTS says it.

**Tips:** test without Roblox in the box next to **Speak**. Pick a voice under **Voice engine** and **Speaker**;
**Info & guides** has the setup guide, **Tags and expressions** (the sound tags each voice engine understands), the
translation guide and **Voice engines on this PC**. **Nobody can hear you?** Check the two
devices above, that you're not muted, and that RPTTS says it is running.

## The voices

Pick a voice engine and a speaker in the main window. A voice's files download the first time you pick it (the menu
shows the size); after that it works offline. Sizes below are downloads.

### Built-in voices (from RTTS)

These come with RPTTS and need no extra setup.

| Voice | What it is | Download |
|---|---|---|
| **eSpeak** | The classic robotic voice of [eSpeak NG](https://github.com/espeak-ng/espeak-ng). Instant, tiny, almost no processor time, many languages. Not AI. | none |
| **Piper Low, Medium, High** | Light neural voices from [Piper](https://github.com/rhasspy/piper) ([voices](https://huggingface.co/rhasspy/piper-voices)): English (Lessac, Alba, Alan, Ryan), Spanish, French, Portuguese, German, Italian (Serena, new in 0.9.1), Hindi, Russian, Arabic and Chinese voices. Fast on any PC. | 63-121 MB per voice |
| **Kokoro Faster, Kokoro Best** | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), an 82-million-parameter model by hexgrad, run through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx). Very natural, with dozens of voices (English, Spanish, French, Hindi, Portuguese, and since 0.9.1 Italian, Japanese and Mandarin). Runs on almost any PC. The default voice. Its Japanese and Mandarin voices need a one-time setup of their reader ([misaki](https://github.com/hexgrad/misaki), about 300 MB, on the processor): RPTTS offers it when you pick one. | 92 MB (Faster) or 326 MB (Best), plus a 28 MB voice pack |
| **⚡ Orpheus** | [Orpheus TTS](https://github.com/canopyai/Orpheus-TTS) by Canopy Labs, a 3-billion-parameter model ([Unsloth's GGUF version](https://huggingface.co/unsloth/orpheus-3b-0.1-ft-GGUF)) run by [llama.cpp](https://github.com/ggml-org/llama.cpp), with the [SNAC](https://github.com/hubertsiuzdak/snac) decoder ([ONNX version](https://huggingface.co/onnx-community/snac_24khz-ONNX)). The most realistic of the built-in voices, English only: Tara, Leah, Jess, Mia, Zoe, Leo, Dan, Zac. Needs a strong graphics card (NVIDIA, AMD or Intel). | 2.2 GB |

### Voice engines RPTTS adds

These run in their own Python environments, set up by the installer (or a Start menu shortcut). Chatterbox, Qwen3-TTS
and character voices run best on an NVIDIA graphics card; Qwen3-TTS needs one. **Experimental:** on an AMD Radeon
RX 9000 or RX 7000 card they can run with AMD's PyTorch for Windows, and Kokoro on the graphics card of any PC
(Custom setup: "Experimental: AMD graphics card"; not yet tested on AMD cards by RPTTS's author).

| Voice | What it is | Download |
|---|---|---|
| **Chatterbox Turbo** | [Chatterbox](https://github.com/resemble-ai/chatterbox) by Resemble AI, its 350-million-parameter Turbo model. Very expressive, and it performs sound tags like `[laugh]`, `[sigh]`, `[whispering]` and `[angry]` itself. Fast enough for chat on a mid-range NVIDIA card. The one I use most. | 1.9 GB + 1.1 GB shared |
| **Chatterbox Nano** | Chatterbox's 110-million-parameter model: lighter and quicker, with the same sound tags. | 0.9 GB + 1.1 GB shared |
| **Chatterbox** | Resemble AI's original 500-million-parameter Chatterbox. Natural and steady, slower. Needs an NVIDIA card. | 3.2 GB |
| **Pocket TTS** | [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) by Kyutai, a 100-million-parameter model made for the processor: no graphics card needed, and it speaks while the sentence is being made. English, 21 voices ([sources](https://huggingface.co/kyutai/tts-voices)): Alba, Anna, Azelma, Caro, Charles, Cosette, Eponine, Eve, Fantine, George, Jane, Javert, Jean, Marius, Mary, Michael, Paul, Vera, Bill, Peter, Stuart. Since 0.9.1 also Italian (Kyutai's Italian model: Giovanni and the English voices' speakers) and Japanese ([Pocket TTS Japanese](https://huggingface.co/takuma104/pocket-tts-ja-cc) by takuma104, a community model: ten synthetic voices). Since 0.9.2 also German (Kyutai's German model: Jürgen and the English voices' speakers), Brazilian Portuguese (Kyutai's Portuguese model: Rafael and the English voices' speakers) and Russian ([Shtorm-PocketTTS-RU](https://huggingface.co/ArtShtorm/Shtorm-PocketTTS-RU) by ArtShtorm, a community model: six voices made for RPTTS), each downloaded when you pick one of its voices. | 350 MB English, 355 MB Italian, 226 MB Japanese, 357 MB German, 357 MB Portuguese, 438 MB Russian |
| **Qwen3-TTS 0.6B** | [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) by Alibaba's Qwen team, run with [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts). Natural, speaks while it is made. Nine speakers (Ryan, Aiden, Vivian, Serena, Ono Anna, Sohee, Uncle Fu, Dylan, Eric), each in English, Spanish, French, Portuguese, German, Italian, Russian, Chinese and Japanese. | 2.5 GB |
| **⚡ Qwen3-TTS 1.7B** | The larger Qwen3-TTS: the most natural voices in RPTTS, with speaking tones and style tags like `<laugh>`. 8 GB of video memory recommended when a game runs too. | 4.5 GB |
| **⚡ Qwen3-TTS 1.7B int8** | Experimental: the same model with 8-bit weights, made when it loads. About 1 GB less video memory and faster. | (same files as 1.7B) |

Chatterbox notes: Resemble AI retired Chatterbox in August 2026; the code and models stay public under MIT but are no
longer maintained. Every Chatterbox output carries Resemble's inaudible [PerTh](https://github.com/resemble-ai/Perth)
watermark, as in Resemble's own code.

### Voices made for RPTTS

These come with RPTTS. They were made on my PC only from the speech of the AI voices named here; no recordings of
people were used.

| Voices | For | How they were made |
|---|---|---|
| **Vivian, Serena, Ono Anna, Ryan** | Chatterbox (all three models) | From about 25 seconds of speech by the Qwen3-TTS 1.7B speakers of the same names (`tts_worker/make_voice.py`), so Chatterbox can speak in a voice close to theirs. |
| **Heart, Turbo, Zoe** | Qwen3-TTS 1.7B | Speaker profiles computed by Qwen3-TTS's own speaker encoder ([1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base)) from 35-90 seconds of speech by Kokoro's Heart, Chatterbox Turbo's built-in voice and Orpheus's Zoe (`tts_worker/make_qwen_voice.py`). |
| **Vivian, Serena, Sohee, Ryan, Aiden, Uncle Fu** (Russian) | Pocket TTS Russian | Short Russian speech samples generated with the Qwen3-TTS 1.7B speakers of the same names. Pocket TTS uses these samples to produce the six voices. |
| **Sound-tag recordings** | Qwen3-TTS (laughs, sighs, coughs, gasps, groans, sniffs, throat clears, shushes, in several lengths) | Qwen3-TTS can't make these sounds itself, so they were recorded with Chatterbox Turbo in the voices above (the long laughing fit is Qwen3-TTS's own laugh) and are played where the tag is (`tts_worker/make_vocal_fx.py`). |

### Which voice should I pick?

| Your PC | Try |
|---|---|
| Any PC | Kokoro Best (natural), Pocket TTS (natural, on the processor), Piper or eSpeak (lightest). **Info & guides > Voice engines on this PC** shows which voices run on your PC. |
| NVIDIA graphics card | Chatterbox Turbo (expressive, sound tags), Qwen3-TTS 1.7B or 1.7B int8 (most natural) |
| AMD Radeon RX 9000 / RX 7000 (experimental) | Kokoro Best on the graphics card, Chatterbox Turbo, Qwen3-TTS 1.7B |
| Lower FPS in Roblox while it speaks | A lighter voice: Chatterbox Nano, Qwen3-TTS 0.6B, Kokoro or Pocket TTS. Resource Protection suggests one when the card is overloaded. |

## Character voices (RVC)

A character voice changes **who** you sound like. The voice engine speaks your message as usual, and then
[RVC (Retrieval-based Voice Conversion)](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI) turns
that speech into a character's voice, keeping your words, timing and expression:

**What you type → voice engine (says the words) → character voice (changes the voice) → VB-CABLE → Roblox**

**RPTTS includes no character voices:** you import RVC voice models yourself. Only use voices you have the right to
use, don't use anyone's voice to deceive people, and follow Roblox's rules.

### Voice engines and character voices: the difference

| | Voice engine (text-to-speech, TTS) | Character voice (RVC) |
|---|---|---|
| Starts from | your text | the voice engine's speech (sound, not text) |
| Decides | the words, pronunciation, rhythm, emotion and language | the sound of the voice: who it seems to be |
| Needed? | always | no, it's optional |
| Comes with RPTTS | yes: the voices in [The voices](#the-voices) | no: you import voice models (`.pth` and `.index` files) |

How RVC does it, in short:

1. **HuBERT**, a speech model, listens to the voice engine's speech and keeps *what* is said, without *who* said it.
2. **RMVPE** follows the speech's pitch, the melody of the sentence. The **Pitch** slider moves it up or down.
3. The character's **voice model** (`.pth`) says that content, with that melody, in the character's voice.
4. The **index** (`.index`, optional) pulls the result towards the character's own recordings: accent and small
   details of the voice. This lookup is the "retrieval" in the name. **Index strength** sets how much.

HuBERT and RMVPE come from the [RVC project](https://huggingface.co/lj1995/VoiceConversionWebUI) and are downloaded
by the character voice setup; only the voice model and its index are yours.

### Why it's optional

Every voice engine works on its own. A character voice adds a second step that needs:

- its own setup: about 3 GB to download, 4.9 GB on disk (part of the **Full** installation, or later in
  **Settings > Models and Languages > Show: Voice engines**);
- about 1 GB of video memory while it is on (measured: 964 MB on an NVIDIA card, on top of the voice engine);
- a moment longer before each message starts (a few hundredths of a second on an NVIDIA card).

Use it when you want one particular character's voice that no voice engine has. Choose **Off** under **Character**
and RPTTS speaks with the voice engine alone, using nothing for RVC.

### The files: .pth and .index

- **`.pth`, the voice model** (needed): the character's voice, usually 50-110 MB. Use the small file that is made for
  using the voice (in RVC's `weights` folder), not the much bigger training checkpoints named `G_*.pth` or `D_*.pth`.
- **`.index`, the feature index** (optional, recommended): details from the character's training recordings that make
  the result sound more like the character. It is usually named `added_..._v2.index` (not `trained_...index`). Without
  it the voice still works.
- **Which models work:** RVC v1 and v2 models at 32, 40 or 48 kHz with the usual HiFi-GAN vocoder. That is what the RVC
  WebUI makes, and what [Applio](https://github.com/IAHispano/Applio) makes with its HiFi-GAN vocoder. Models made with
  Applio's MRF HiFi-GAN or RefineGAN vocoders, and other kinds of voice model (so-vits-svc, Diff-SVC, ONNX exports),
  don't load yet. RPTTS checks every file when you import it and tells you why if it can't use it.
- **Safety:** a `.pth` is a Python pickle, which could run code, so RPTTS reads it with a restricted loader that accepts
  only model data, then keeps a plain `.safetensors` copy in `models\rvc_voices`. Your original files are not changed.

### Where to get voice models

- **Make your own** (the voice is then yours to use): record yourself, or a friend or voice actor who agrees, and train
  a model with [Applio](https://github.com/IAHispano/Applio) or the
  [RVC WebUI](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI). Ten minutes or more of clean
  speech (no music, echo or background noise) is a good start. Training needs a strong NVIDIA graphics card or a
  cloud notebook.
- **Shared models:** many people share RVC voice models, for example on
  [Hugging Face](https://huggingface.co/models?search=rvc) and in voice model libraries and communities. Before you use
  one, check whose voice it is and what its page allows. Many shared models copy real people (singers, streamers,
  actors) or characters without permission: don't use those. A voice model is only a `.pth` and an `.index` file (often
  in a `.zip`): never run an `.exe` or a script that comes with one.

### Import a character voice, step by step

1. **Set up character voices once.** The installer does this when **Character voices (RVC)** is ticked (it is part of
   **Full**); otherwise install it in **Settings > Models and Languages > Show: Voice engines** (or Start menu >
   RPTTS > Set up character voices). The **Character voices** tab says
   so when they aren't set up.
2. **Put the `.pth` and its `.index` in one folder.** If the voice came as a `.zip`, unzip it first.
3. In RPTTS, open the **Character voices** tab and click **Import...**, then pick the `.pth`. RPTTS finds the `.index`
   next to it (only a valid index with vectors in it: an empty `trained_...` one is skipped); if there is none or it
   can't tell which one belongs to the model, it asks whether you want to pick it. If the only index there is empty or
   invalid, it says why and lets you pick another, import without one (Index strength goes to 0 %) or cancel.
4. **Type a name** for the list. RPTTS checks and imports the files (a few seconds), picks the voice under
   **Character** and starts it (the first start takes a few seconds). The line under the controls then shows the model
   (for example `RVC v2 · 40 kHz · with index`) and what it runs on.
5. **Try it:** type a line in the box next to **Speak** (at the bottom of the main window) and press **Speak**. Your
   listeners in Roblox hear the same.
6. **Tune it** with **Pitch** and **Index strength** (below), and try a few voice engines and speakers on the **Voice**
   tab: the one underneath matters (see [The base voice matters](#the-base-voice-matters)).
7. **Save a profile:** click **Save...** next to **Profile** and type a name. A profile keeps the character voice, pitch,
   index strength, speed, and the voice engine and speaker underneath, so switching characters later is one pick in
   the **Profile** list. **Delete** removes a profile, not the voice.

**Remove** deletes RPTTS's copy of the character voice picked under **Character** (your original files stay where
they were). **Settings > Character voices > Open voices folder** shows the imported voices.

### Pitch and index strength

**Pitch** moves the voice up or down in semitones, from -24 to +24 (12 semitones is one octave). RVC keeps the melody
of the voice engine's speech and shifts it by this amount before the character's voice says it, so set it to bring
the voice engine's range to the character's:

| Voice engine's speaker | Character | Try |
|---|---|---|
| Lower (male-sounding) | higher (female-sounding) | +8 to +12 |
| Higher (female-sounding) | lower (male-sounding) | -8 to -12 |
| About the same range | | 0, then small steps |

A character voice only sounds right in roughly the range it was trained on: too high or too low and it squeaks,
cracks or turns robotic. Change it a few steps at a time and listen. (This isn't the **Output pitch** in Voice
Options, which moves the finished sound: see [Output pitch](#output-pitch).)

**Index strength** (0-100 %, 75 % to start) decides how much of the `.index` is used. Higher sounds more like the
character's recordings; lower is clearer and closer to the voice engine. If words get slurred or metallic, lower it
(50 % or less); if the voice doesn't sound enough like the character, raise it. Without an index it does nothing.

### The base voice matters

The voice engine's speech is what RVC changes, so the character keeps everything about it except the voice itself:
the words, pronunciation, accent, rhythm, emotion, laughs and sighs. In practice:

- **Pick a speaker close to the character:** a similar range (then Pitch can stay near 0) and a similar way of
  speaking. A calm speaker makes a calm character; an expressive voice engine (Chatterbox Turbo, Qwen3-TTS) gives an
  expressive one.
- **Clear speech converts best.** A robotic voice (eSpeak) gives a robotic character; mumbled or very fast speech
  gives mumbled results. Speed (Voice Options) slows it down.
- **The character speaks the voice engine's language**, translated messages too, with the voice engine's accent.
- **Save the pairing as a profile** once it sounds right.

### Graphics card or processor

Character voices run in a helper process that RPTTS starts and stops by itself. **Settings > Character voices** has:

- **Run them on:** Automatic (the NVIDIA graphics card when it works, otherwise the processor), Graphics card (NVIDIA
  CUDA) or Processor (slower).
- **Speak while converting:** with Orpheus and the PyTorch voice engines, speech starts while the rest is still being
  converted. It needs an NVIDIA card; without it each message is converted whole before it plays.
- **Speed preset:** Automatic (recommended), Performance (starts soonest), Balanced, or Gaming (lightest on the game).

On an NVIDIA card a character voice adds very little delay. On the processor it works, but each message is converted
whole before it plays, which can add a few seconds to every message: fine for testing, slow for chat. With a game
running, the voice engine, the character voice and the game share the graphics card: if Roblox lags, pick a lighter
voice engine (Kokoro, Pocket TTS, Chatterbox Nano or Qwen3-TTS 1.7B int8) or the Gaming preset. Resource Protection
(Settings > General) tells you when the card stays overloaded.

### When a character voice doesn't work

| What you see or hear | What to do |
|---|---|
| "Character voices aren't set up yet" | Run the installer again and tick **Character voices (RVC)**, or use **Start menu > RPTTS > Set up character voices**. What happened is in `setup-characters.log` in the RPTTS folder. |
| "This is a training checkpoint" or "This file is ... MB" | You picked a training file (`G_*.pth`, `D_*.pth`). Use the small `.pth` from the model's `weights` folder. |
| "...in PyTorch's old format" | Save the model again with a recent RVC WebUI or Applio, or export it again. |
| "...uses the RefineGAN vocoder" (or another vocoder) | That model was made with a vocoder RPTTS doesn't support yet (only HiFi-GAN). |
| "This isn't an RVC voice model" | The file is something else (often a so-vits-svc model or another program's file). |
| Robotic, squeaky or cracking voice | Bring **Pitch** closer to the character's range, lower **Index strength**, try another speaker. A badly trained model can't be fixed with settings. |
| Sounds too much like the voice engine | Raise **Index strength**; check that the line says `with index` (if not, remove the voice and import it again with its `.index`); pick a speaker closer to the character. |
| Slurred or mumbled words | Lower **Index strength**, slow down **Speed**, or pick a clearer speaker. |
| Messages start late | Use an NVIDIA card with **Speak while converting** on, and the Performance or Automatic preset. On the processor, a delay is expected. |
| "Character voice failed. The last message used your regular speaker." | RPTTS restarts the helper by itself. If it keeps happening, **Settings > Character voices > Open worker log** shows what happened: [report it](#reporting-a-problem) with that log. |
| "Character voice is still loading" | The voice is starting; the next message uses it. |

## Translate my speech

Tick **Translate my speech**, pick a language under **Into**, and type in English: your listeners hear Japanese,
Mandarin Chinese, Polish, Italian, Portuguese (Brazilian), Russian, German or Arabic (Modern Standard). Translation runs on your PC with [CTranslate2](https://github.com/OpenNMT/CTranslate2)
and [SentencePiece](https://github.com/google/sentencepiece), only while the box is ticked. Each language's model
downloads once (a few hundred MB) and is converted on your PC to a smaller, faster format.

| Into | Model | Licence |
|---|---|---|
| Japanese | [FuguMT en-ja](https://huggingface.co/staka/fugumt-en-ja) by Satoshi Takahashi ([blog](https://staka.jp/wordpress/?p=413)) | CC BY-SA 4.0. The author publishes it for research purposes and gives no guarantee. |
| Mandarin Chinese | [OPUS-MT eng-zho](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-zho/README.md) by the University of Helsinki | CC BY 4.0 |
| Polish | [OPUS-MT eng-pol](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-pol/README.md) by the University of Helsinki | CC BY 4.0 |
| Italian (0.9.1) | [OPUS-MT eng-ita](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-ita/README.md) by the University of Helsinki | CC BY 4.0 |
| Portuguese (0.9.1B) | [OPUS-MT eng-por](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-por/README.md) by the University of Helsinki | CC BY 4.0 |
| Russian (0.9.1B) | [OPUS-MT eng-rus](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-rus/README.md) by the University of Helsinki | CC BY 4.0 |
| German (0.9.2) | [OPUS-MT eng-deu](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-deu/README.md) by the University of Helsinki | CC BY 4.0 |
| Arabic (0.9.2) | [OPUS-MT eng-ara](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-ara/README.md) by the University of Helsinki | CC BY 4.0 |

Tags like `[laugh]` are never translated, and dictionary words keep their spelling. If a translation fails, RPTTS
speaks your English and says so. Voices that don't officially speak the target language try anyway (experimental
pronunciation). Translation is machine translation: it can be wrong.

Portuguese is spoken by Qwen3-TTS, Pocket TTS, Kokoro (Dora, Alex, Santa), Piper (Faber) and eSpeak; Russian by
Qwen3-TTS, Pocket TTS, Piper (Irina, Ruslan) and eSpeak; German by Qwen3-TTS, Pocket TTS, Piper (Thorsten) and eSpeak;
Arabic only by Piper (Kareem). Kokoro's other voices read Portuguese and Russian with eSpeak's pronunciation
(experimental). For Pocket TTS, pick one of its voices in that language (Voice > Language): its English voices
read other languages as English. The English-only voice engines (Chatterbox, Orpheus, Piper's English voices) can't
read Russian or Arabic letters, so for those languages pick one of the voices above.

## Output pitch

**Voice Options > Output pitch** runs from 1 to 100, with **50** keeping the original pitch. The endpoints lower or
raise the finished voice by one octave, with fractional semitone steps in between. It works with every voice
engine and with or without a character voice, at the same speaking speed. Double-click to reset to 50.
**Save Settings** and character profiles keep the pitch, including settings saved with the earlier slider.

It isn't the same as a character voice's **Pitch**. That one changes the melody the character voice speaks with and
keeps the character's own sound. Output pitch moves the whole sound, so a few steps up sound younger or smaller, a few
steps down bigger or older, and large steps sound like an effect. It runs on the processor and uses about 1 % of one
processor core while speaking; in tests the first sound came as quickly as without it.

## Audio filters

Use the **Filters** tab to add **Gas Mask**, **Robotic**, **Glitch** or **Double Voice** to the finished voice. Turn
on any combination and set each filter's **Amount** from 1 to 100. Filters work with every voice engine and with
character voices. **Save Settings** and character profiles keep your filter settings.

## Roleplay chat

- **Translate keybind.** Pick a key under **Settings > Keybinds > Translation** to toggle **Translate my speech**
  while you play. Download your chosen language once using the app before using the key in Roblox.
- **Skip roleplay actions.** Under **Settings > General > Experimental**, turn on **Don't speak roleplay actions**.
  In `*waves* Good evening`, RPTTS translates and speaks “Good evening”. Roblox still gets the full chat message.
- **Resume a draft.** If you click away from Roblox chat or switch windows mid-message, press `/` in Roblox again
  to resume the draft. RPTTS assumes the cursor is at the end. Pressing Enter while the draft is on hold clears it.

## Updating

When RPTTS starts, it asks GitHub whether there is a newer release (unless you turned that off) and asks you before
installing it. To update without being asked, turn on **Install updates automatically** in
**Settings > General > About and updates**. An update:

- only runs if the downloaded installer's size and SHA-256 match what GitHub lists for it;
- keeps your voices, character voices and settings;
- reruns setup in the background when an already installed component's setup files change;
- opens RPTTS again when it is done.

You can also download a newer installer from [Releases](https://github.com/RennySilence/RPTTS/releases) and run it
over your copy. The main header shows your version under **BETA**. After an upgrade, RPTTS shows the current
release notes once. You can close them and reopen the full offline history under **Info & guides > What's New**.

If you are updating from 0.9.1C, the old update prompt may show **0.9.2.1**, the GitHub tag number for RPTTS **0.9.2**.

Updates come only from the latest regular release: RPTTS never offers a pre-release such as RPTTS AMD Experimental,
and the AMD Experimental test build never updates itself (install a newer test build by hand).

## Uninstalling

Use **Windows Settings > Apps > Installed apps > RPTTS (Beta) > Uninstall** (or **Uninstall RPTTS** in the Start
menu folder). RPTTS AMD Experimental has its own entry and is uninstalled on its own. It removes RPTTS and everything its setup added (the voice engines' environments, Python and uv), then
asks whether to also delete your downloaded voices, imported character voices and settings. Choose No to keep them
for a reinstall. VB-CABLE is a separate program: uninstall it in Apps if you no longer need it.

## Where RPTTS keeps things

| What | Where |
|---|---|
| RPTTS, its voices and voice engines | `%LOCALAPPDATA%\Programs\RPTTS` (or the folder you chose); voices in `models` |
| Settings, character profiles, dictionaries, error log | `%APPDATA%\RTTS-Custom` |
| RPTTS AMD Experimental (test build) | `%LOCALAPPDATA%\Programs\RPTTS-AMD` and `%APPDATA%\RPTTS-AMD` |
| Voice engine setup logs | `setup-*.log` in the RPTTS folder |
| Installer log | `%TEMP%\Setup Log <date>.txt` |

## Only download RPTTS from here

The only official download is the [Releases](https://github.com/RennySilence/RPTTS/releases/latest) page of
**github.com/RennySilence/RPTTS**. Roblox tools are often re-uploaded with malware added, so don't download RPTTS from
Discord, YouTube or TikTok links, file hosts, download sites, Roblox games or other GitHub repositories.

Signs of a fake: it asks for your Roblox password, cookie or 2-step code, tells you to turn off your antivirus, costs
money, or comes as anything other than `RPTTS-Setup-<version>.exe` (or `RPTTS-Setup-<version>-AMD-Experimental.exe` from
this repository's pre-release). **RPTTS never does any of that.** If you find a
fake, please [open an issue](https://github.com/RennySilence/RPTTS/issues).

## Help & Support

Open **Info & guides > Help & Support** for audio troubleshooting and links to the official RPTTS Discord and the
optional Ko-fi page. RPTTS and all its features are free.
[RPTTS Discord](https://discord.gg/Sxyc5N5qRG) · [Ko-fi](https://ko-fi.com/rennysilence)

## Reporting a problem

Report bugs on the [Issues](https://github.com/RennySilence/RPTTS/issues) page: what you did, what happened, your
graphics card, and which voice engine and character voice you used. These files help, and sharing them is always
your choice:

| File | Where | What it is |
|---|---|---|
| Diagnostics | `%APPDATA%\RTTS-Custom\diagnostics\session-<date>-<time>.jsonl` | Timings and memory use, for slowdowns and lag (see below). |
| Error log | `%APPDATA%\RTTS-Custom\error.log` | Errors RPTTS ran into. |
| Setup logs | `setup-*.log` in the RPTTS folder | What happened while a voice engine or the character voices were set up. |
| Character voice log | **Settings > Character voices > Open worker log** | What the character voice helper did. |

**Diagnostics are off unless you turn them on:**

1. Open **Settings > General** and tick **Record performance diagnostics** under **Diagnostics**.
2. Use RPTTS as usual until the problem happens again. RPTTS saves how long each message took at each step and,
   every 5 seconds, how busy the graphics card and memory are (a few milliseconds of processor time).
3. Click **Open folder** in the same box: the newest `session-....jsonl` file is the session you just had.
4. Untick the box when you're done. The files stay on your PC until you delete them.

**Check before you share.** The files are plain text: open them with Notepad. Diagnostics never contain what you
type, only each message's length and the names of tags like `[laugh]`. They do contain your graphics card and driver,
memory figures, the settings that affect speed, and which voice engines and character voices you used. The error log
and the setup logs can contain folder paths with your Windows user name. To share them, zip the files (right-click >
**Compress to ZIP file**, or **Send to > Compressed (zipped) folder**) and drag the `.zip` into your issue. The
**Make report** button next to **Open folder** only works when RPTTS runs from its source code.

## FAQ

**The setup window showed `error: Failed to create Python minor version link directory` (os error 448).** That
message is expected when the installer sets up a voice engine, and harmless. Windows' RedirectionGuard, a protection
the installer turns on, doesn't let uv (the tool that downloads Python) follow a shortcut folder it has just made.
Python is installed anyway and the setup carries on. Only a line starting with `[ERROR]` means a setup failed.

**My antivirus flags it.** RPTTS reads what you type (only while it is started, and by default only while Roblox is
the active window), which is also what keyloggers do, so some antivirus programs are suspicious of it. The full source
is here for anyone to check.

**Roblox lags while RPTTS speaks.** Pick a lighter voice (see [Which voice should I pick?](#which-voice-should-i-pick)).
Resource Protection (Settings > General) warns you when the graphics card stays overloaded and suggests one.

**A voice engine says it isn't set up.** Click **Set up** to follow the installation inside RPTTS. You can also
select it in the installer or open a **Set up** shortcut from the Start menu. **Details** on a failed installation
shows the error and the full log's location. Installer setup logs are `setup-*.log` in the RPTTS folder. If the message
says the voice needs an NVIDIA graphics card, your PC doesn't have one: pick a voice that runs on the processor
(Kokoro, Piper, Pocket TTS, eSpeak).

**A message I sent while a voice was loading wasn't spoken.** If you pick another voice before the first one is
ready, messages sent for the first one are skipped (the status bar says so), and so are messages that waited more
than 2 minutes for a voice to load.

**Something went wrong.** Most errors are saved in `%APPDATA%\RTTS-Custom\error.log`. If you report a bug, please
include that file (check it first: it can contain file paths of your PC). See [Reporting a problem](#reporting-a-problem).

**Can I keep the original RTTS?** Yes. RPTTS installs separately and never changes the original or its settings.

**Does it work on Mac or Linux?** No, Windows only.

## Known limitations (beta)

- Windows 10 or 11, 64-bit only. The installer isn't code-signed, so Windows SmartScreen warns about it.
- The best voices are large downloads and need an NVIDIA graphics card (Qwen3-TTS can't run without one; Chatterbox
  runs on the processor too, but slowly).
- Chatterbox is no longer maintained upstream.
- AMD Radeon support is experimental and hasn't run on AMD hardware yet: parts may fail to load, be slow or sound
  wrong. Qwen3-TTS 1.7B int8 is slower than real time on AMD for now. See the [AMD tester guide](docs/amd-testers.md).
- Polish, Russian with Kokoro, and other languages a voice doesn't officially speak are experimental
  pronunciation. Voice engines that only speak English can't read Russian or Arabic letters.
- Arabic is written without most vowels, and translations add only some vowel marks: Piper's Kareem, the only Arabic
  voice, has to guess the rest, so some words come out wrong. No Pocket TTS model for Arabic exists yet.
- Pocket TTS's Russian model reads Cyrillic only: RPTTS writes numbers as Russian words and spells English names in
  Cyrillic letters, roughly. Its Russian stress is learned without stress marks, so it is sometimes wrong.
- Output pitch moves the whole sound, including what makes a voice sound like itself: large steps sound processed.
- Kokoro's Mandarin voices are its weakest (its author rates them lowest: little training data). Pocket TTS's
  Japanese model is a community model: it misreads some words and can add a short sound at the end.
- Chinese or Japanese typed with an input method (like Pinyin) can't be read; type in English with translation on, or
  paste with Ctrl+V.
- Settings > General > Diagnostics > **Make report** only works when RPTTS runs from its source code. In the
  installed RPTTS, click **Open folder** and attach the newest files to your bug report instead
  ([Reporting a problem](#reporting-a-problem)).

## Links and licences

RPTTS's own code is under the [MIT licence](LICENSE), like RTTS. Everything below has its own licence; the voice
models are downloaded from their original sources, not redistributed, except the voices made for RPTTS.

| Project | Used for | Licence |
|---|---|---|
| [RTTS](https://github.com/RobloxTTS/RTTS) | The app RPTTS is built on | MIT |
| [Chatterbox](https://github.com/resemble-ai/chatterbox) ([Turbo](https://huggingface.co/ResembleAI/chatterbox-turbo), [standard](https://huggingface.co/ResembleAI/chatterbox), [Nano](https://huggingface.co/ResembleAI/chatterbox-nano)) | Chatterbox voices | MIT (code and models) |
| [Perth](https://github.com/resemble-ai/Perth) | Chatterbox's watermark | MIT |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | Chatterbox's decoder is adapted from it; RPTTS's streaming follows CosyVoice 2 | Apache-2.0 |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) ([model](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning), [voices](https://huggingface.co/kyutai/tts-voices)) | Pocket TTS, English, Italian, German and Portuguese | Code MIT; models CC BY 4.0; voices CC BY 4.0 or CC0, except Cosette and Jean: CC BY-NC 4.0 (non-commercial use only) |
| [Pocket TTS Japanese](https://huggingface.co/takuma104/pocket-tts-ja-cc) by takuma104, based on Pocket TTS by Kyutai | Pocket TTS's Japanese voices | CC BY 4.0 (its voices were made with Irodori-TTS, MIT) |
| [Shtorm-PocketTTS-RU](https://huggingface.co/ArtShtorm/Shtorm-PocketTTS-RU) by ArtShtorm, based on Pocket TTS by Kyutai | Pocket TTS's Russian voices | CC BY 4.0 (its voices were made for RPTTS with Qwen3-TTS, Apache-2.0) |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) ([0.6B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice), [1.7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice), [1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base)) | Qwen3-TTS voices; the Base model's speaker encoder made the Heart, Turbo and Zoe profiles | Apache-2.0 |
| [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts), [qwen-tts-hf](https://pypi.org/project/qwen-tts-hf/) | Running Qwen3-TTS | MIT; Apache-2.0 |
| [RVC](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI), [rvc-python](https://github.com/daswer123/rvc-python) | Character voices (parts adapted in `rvc_worker`) | MIT |
| [HuBERT and RMVPE base models](https://huggingface.co/lj1995/VoiceConversionWebUI) | Character voices | From the RVC project |
| [PyTorch](https://pytorch.org) | Runs the voice engines and character voices | BSD-3-Clause |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2), [SentencePiece](https://github.com/google/sentencepiece) | Translate my speech | MIT; Apache-2.0 |
| [FuguMT en-ja](https://huggingface.co/staka/fugumt-en-ja) | Japanese translation | CC BY-SA 4.0 |
| [OPUS-MT / Tatoeba-MT](https://github.com/Helsinki-NLP/Tatoeba-Challenge) (eng-zho, eng-pol, eng-ita, eng-por, eng-rus, eng-deu, eng-ara) | Mandarin, Polish, Italian, Portuguese, Russian, German and Arabic translation | CC BY 4.0 |
| [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | Kokoro voices | Apache-2.0; MIT |
| [misaki](https://github.com/hexgrad/misaki) with [fugashi](https://github.com/polm/fugashi) (MeCab), [UniDic-lite](https://github.com/polm/unidic-lite), [jieba](https://github.com/fxsjy/jieba), [pypinyin](https://github.com/mozillazg/python-pinyin) and [cn2an](https://github.com/Ailln/cn2an) | Kokoro's Japanese and Mandarin reader (optional setup) | Apache-2.0; MIT and BSD-3-Clause (MeCab); MIT and BSD-3-Clause (UniDic); MIT; MIT; MIT |
| [Piper](https://github.com/rhasspy/piper), [piper-voices](https://huggingface.co/rhasspy/piper-voices) | Piper voices | MIT; each voice's own licence (see its model card) |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | eSpeak, and pronunciation for Kokoro | GPL-3.0 |
| [Orpheus TTS](https://github.com/canopyai/Orpheus-TTS) ([GGUF](https://huggingface.co/unsloth/orpheus-3b-0.1-ft-GGUF)) | Orpheus voices; Orpheus's Zoe was also used for the Zoe profile | Code Apache-2.0; the model is built on Meta's Llama 3.2 (Llama 3.2 Community License): Built with Llama |
| [llama.cpp](https://github.com/ggml-org/llama.cpp), [SNAC](https://github.com/hubertsiuzdak/snac) | Running Orpheus | MIT |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Kokoro, Orpheus's decoder | MIT |
| [uv](https://github.com/astral-sh/uv), [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | Setting up the voice engines | MIT or Apache-2.0; Python's own licence |
| [VB-CABLE](https://vb-audio.com/Cable/) | The virtual microphone (separate, not included) | Donationware by VB-Audio Software |
| [Space Mono](https://github.com/googlefonts/spacemono) | The app's font (ships with it, `FONT-LICENSE.txt`) | SIL Open Font License 1.1 |
| [Inno Setup](https://jrsoftware.org/isinfo.php), [PyInstaller](https://pyinstaller.org) | The installer and the exe | Inno Setup licence; GPL-2.0 with an exception for built programs |

The voice engine folders (`tts_worker`, `rvc_worker`, `translate_worker`, `g2p_worker`) each have a
`THIRD_PARTY_NOTICES.md` with the exact versions, commits and changes made.

RPTTS.exe itself packs Python, Tcl/Tk, NumPy, ONNX Runtime, kokoro-onnx, sounddevice with PortAudio, pynput
(LGPL-3.0), phonemizer and eSpeak NG (GPL-3.0) and a few small libraries.
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt), installed next to RPTTS.exe, has each of their licences in full
and where to get their source code. Because the exe includes GPL-3.0 parts, RPTTS.exe as a whole is distributed under
the terms of the GPL-3.0; RPTTS's own code stays under the MIT licence.

## Build it yourself

You need Windows, Python 3.13 with tcl/tk (from python.org), and preferably [uv](https://github.com/astral-sh/uv).

1. `setup_rvc.ps1` makes RPTTS's own environment (`.venv`) and the character voice environment (`.venv-rvc`).
2. `setup_engines.ps1` sets up the voice engines (`-Engine chatterbox`, `pocket`, `qwen3`, `translate` or `all`).
3. Qwen3-TTS 1.7B int8 needs its CUDA kernel: `tts_worker\kernels\build_kernels.py` (CUDA toolkit and Visual Studio's
   C++ tools), or copy `tts_worker\kernels\rtts_w8a16.cp312-win_amd64.pyd` from an installed RPTTS.
4. The [voices made for RPTTS](#voices-made-for-rptts) aren't in this repository: copy `models\vocal-fx`,
   `models\chatterbox-voices` and `models\qwen3-voices` from an installed RPTTS of the same version, or make them with
   `tts_worker\make_vocal_fx.py`, `make_voice.py` and `make_qwen_voice.py`.
5. Run from source: `.venv\Scripts\pythonw.exe RTTS.py`. Build the exe with `build.bat`, and the installer with
   `make_installer.bat` ([Inno Setup 6.7](https://jrsoftware.org/isdl.php)).

This repository holds everything RPTTS needs to run and to be built. The development notes, measurements and test
scripts that some code comments mention are kept in my development copy.

## Credits

RPTTS stands on the work of the [RTTS](https://github.com/RobloxTTS/RTTS) contributors and every project in
[Links and licences](#links-and-licences). Thank you.

## Disclaimer

RPTTS is an independent project. It is **not affiliated with, endorsed by, or sponsored by Roblox Corporation**.
"Roblox" is a trademark of Roblox Corporation. RPTTS is not made or endorsed by the RTTS team, Resemble AI, Kyutai,
Alibaba, Canopy Labs, VB-Audio Software or any other project listed here. Use RPTTS in line with Roblox's rules.

## Licence

MIT: see [LICENSE](LICENSE). The voice models, translation models and VB-CABLE have their own licences (above), and
RPTTS.exe also contains GPL-3.0 and LGPL-3.0 parts: see [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
