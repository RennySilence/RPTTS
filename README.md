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

## Contents

- [What RPTTS adds to RTTS](#what-rptts-adds-to-rtts)
- [Transparency](#transparency): [built on RTTS](#built-on-rtts), [made with AI assistance](#made-with-ai-assistance),
  [your data](#your-data-no-data-collection), [when RPTTS uses the internet](#when-rptts-uses-the-internet)
- [Install](#install), [VB-CABLE](#vb-cable-the-virtual-microphone), [Getting started](#getting-started)
- [The voices](#the-voices), [Character voices](#character-voices-rvc), [Translate my speech](#translate-my-speech)
- [Updating](#updating), [Uninstalling](#uninstalling), [Where RPTTS keeps things](#where-rptts-keeps-things)
- [FAQ](#faq), [Known limitations](#known-limitations-beta), [Links and licences](#links-and-licences),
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
  Tags window lists what each voice engine understands.
- **Speaking tones** for Qwen3-TTS 1.7B (Voice Options > Tone), such as soft-spoken, playful or serious.
- **Translate my speech:** type in English and your listeners hear Japanese, Mandarin or Polish, translated on your
  PC. A dictionary keeps names and words the way you want them.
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
| Translation models | `huggingface.co` (Japanese), `object.pouta.csc.fi` (University of Helsinki: Mandarin, Polish) | The first time you turn on translation into that language. |
| Voice engine setup | `github.com` (uv, Chatterbox's source code), `releases.astral.sh` (Python), `pypi.org` and `files.pythonhosted.org` (Python libraries), `download.pytorch.org` (PyTorch), `huggingface.co` (RVC base models) | During installation, for the parts you pick, or when you run a **Set up** shortcut. |
| VB-CABLE | `download.vb-audio.com` | Only if you choose to install it in the installer. |

Nothing else. RPTTS doesn't contact the original RTTS project or any server of mine.

## Install

1. **Download** `RPTTS-Setup-<version>.exe` from the [Releases](https://github.com/RennySilence/RPTTS/releases/latest)
   page. That page is the only official download (see [Only download RPTTS from here](#only-download-rptts-from-here)).
2. **Check it (optional):** the release page lists the file's SHA-256 checksum. In PowerShell, in your Downloads
   folder, run `Get-FileHash RPTTS-Setup-<version>.exe` and compare.
3. **Run it.** Windows may say "Windows protected your PC", because the installer isn't code-signed: click
   **More info**, then **Run anyway**.

The installer:

- shows what RPTTS is, who made it, what it does and how your data is used, before anything is installed;
- installs RPTTS for your Windows account only, **without administrator rights**, in
  `%LOCALAPPDATA%\Programs\RPTTS` (or a folder you choose), with Start menu shortcuts and, if you tick it, a desktop
  shortcut;
- lets you pick the extra voices to set up now (each runs in its own window, so you can watch its downloads):

  | Part | Downloads during setup | Disk space |
  |---|---|---|
  | Character voices (RVC) | about 3 GB | about 4.9 GB |
  | Chatterbox Turbo, Chatterbox, Chatterbox Nano | about 3 GB | about 4.6 GB |
  | Pocket TTS | about 300 MB | about 700 MB |
  | Qwen3-TTS 0.6B and 1.7B (NVIDIA only) | about 3 GB | about 4.6 GB |
  | Translate my speech | about 40 MB | about 150 MB |

  **Recommended** sets up character voices, Chatterbox, Pocket TTS and translation; **Everything** adds Qwen3-TTS;
  **Light** (picked for you when no NVIDIA graphics card is found) sets up Pocket TTS and translation. The voices
  themselves download in RPTTS the first time you pick one. You can add any part later by running the installer
  again;
- downloads [uv](https://github.com/astral-sh/uv) by Astral (about 20 MB, checked by SHA-256), which sets up the
  voice engines with a Python of their own (your PC doesn't need Python);
- offers to download and install [VB-CABLE](#vb-cable-the-virtual-microphone) now, or later;
- lets you turn off the update check;
- adds nothing that runs when Windows starts, and changes nothing else on your PC. It writes a log to your Temp folder
  (`Setup Log <date>.txt`).

To set up a part later without the installer, use the **Set up character voices** or **Set up voice engines**
shortcut in the RPTTS Start menu folder.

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
**Info & guides** has a setup guide, the Tags window and a translation guide. **Nobody can hear you?** Check the two
devices above, that you're not muted, and that RPTTS says it is running.

## The voices

Pick a voice engine and a speaker in the main window. A voice's files download the first time you pick it (the menu
shows the size); after that it works offline. Sizes below are downloads.

### Built-in voices (from RTTS)

These come with RPTTS and need no extra setup.

| Voice | What it is | Download |
|---|---|---|
| **eSpeak** | The classic robotic voice of [eSpeak NG](https://github.com/espeak-ng/espeak-ng). Instant, tiny, almost no processor time, many languages. Not AI. | none |
| **Piper Low, Medium, High** | Light neural voices from [Piper](https://github.com/rhasspy/piper) ([voices](https://huggingface.co/rhasspy/piper-voices)): English (Lessac, Alba, Alan, Ryan), Spanish, French, Portuguese, German, Hindi, Russian, Arabic and Chinese voices. Fast on any PC. | 63-121 MB per voice |
| **Kokoro Faster, Kokoro Best** | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), an 82-million-parameter model by hexgrad, run through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx). Very natural, with dozens of voices (English, Spanish, French, Hindi, Portuguese). Runs on almost any PC. The default voice. | 92 MB (Faster) or 326 MB (Best), plus a 28 MB voice pack |
| **⚡ Orpheus** | [Orpheus TTS](https://github.com/canopyai/Orpheus-TTS) by Canopy Labs, a 3-billion-parameter model ([Unsloth's GGUF version](https://huggingface.co/unsloth/orpheus-3b-0.1-ft-GGUF)) run by [llama.cpp](https://github.com/ggml-org/llama.cpp), with the [SNAC](https://github.com/hubertsiuzdak/snac) decoder ([ONNX version](https://huggingface.co/onnx-community/snac_24khz-ONNX)). The most realistic of the built-in voices, English only: Tara, Leah, Jess, Mia, Zoe, Leo, Dan, Zac. Needs a strong graphics card (NVIDIA, AMD or Intel). | 2.2 GB |

### Voice engines RPTTS adds

These run in their own Python environments, set up by the installer (or a Start menu shortcut). Chatterbox, Qwen3-TTS
and character voices run best on an NVIDIA graphics card; Qwen3-TTS needs one.

| Voice | What it is | Download |
|---|---|---|
| **Chatterbox Turbo** | [Chatterbox](https://github.com/resemble-ai/chatterbox) by Resemble AI, its 350-million-parameter Turbo model. Very expressive, and it performs sound tags like `[laugh]`, `[sigh]`, `[whispering]` and `[angry]` itself. Fast enough for chat on a mid-range NVIDIA card. The one I use most. | 1.9 GB + 1.1 GB shared |
| **Chatterbox Nano** | Chatterbox's 110-million-parameter model: lighter and quicker, with the same sound tags. | 0.9 GB + 1.1 GB shared |
| **Chatterbox** | Resemble AI's original 500-million-parameter Chatterbox. Natural and steady, slower. Needs an NVIDIA card. | 3.2 GB |
| **Pocket TTS** | [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) by Kyutai, a 100-million-parameter model made for the processor: no graphics card needed, and it speaks while the sentence is being made. English, 21 voices ([sources](https://huggingface.co/kyutai/tts-voices)): Alba, Anna, Azelma, Caro, Charles, Cosette, Eponine, Eve, Fantine, George, Jane, Javert, Jean, Marius, Mary, Michael, Paul, Vera, Bill, Peter, Stuart. | 350 MB |
| **Qwen3-TTS 0.6B** | [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) by Alibaba's Qwen team, run with [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts). Natural, speaks while it is made. Nine speakers (Ryan, Aiden, Vivian, Serena, Ono Anna, Sohee, Uncle Fu, Dylan, Eric), each in English, Spanish, French, Portuguese, German, Russian, Chinese and Japanese. | 2.5 GB |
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
| **Sound-tag recordings** | Qwen3-TTS (laughs, sighs, coughs, gasps, groans, sniffs, throat clears, shushes, in several lengths) | Qwen3-TTS can't make these sounds itself, so they were recorded with Chatterbox Turbo in the voices above (the long laughing fit is Qwen3-TTS's own laugh) and are played where the tag is (`tts_worker/make_vocal_fx.py`). |

### Which voice should I pick?

| Your PC | Try |
|---|---|
| Any PC | Kokoro Best (natural), Pocket TTS (natural, on the processor), Piper or eSpeak (lightest) |
| NVIDIA graphics card | Chatterbox Turbo (expressive, sound tags), Qwen3-TTS 1.7B or 1.7B int8 (most natural) |
| Lower FPS in Roblox while it speaks | A lighter voice: Chatterbox Nano, Qwen3-TTS 0.6B, Kokoro or Pocket TTS. Resource Protection suggests one when the card is overloaded. |

## Character voices (RVC)

The **Character voices** tab turns the speech of any voice engine into a character's voice with
[RVC (Retrieval-based Voice Conversion)](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI).
**RPTTS includes no character voices:** you import RVC voice models yourself (a `.pth` file, usually with an
`.index` file), for example ones you trained or ones shared for this use. Only use voices you have the right to use,
don't use anyone's voice to deceive people, and follow Roblox's rules.

Imported files are checked before they are used: a `.pth` is a Python pickle, which could run code, so RPTTS reads
it with a restricted loader that accepts only model data, then keeps a plain `.safetensors` copy in
`models\rvc_voices`. Your original files are not changed. Character voices need the RVC base models (HuBERT and
RMVPE from the [RVC project](https://huggingface.co/lj1995/VoiceConversionWebUI)), which the character voice setup
downloads. An NVIDIA graphics card is recommended; on the processor they are slow.

## Translate my speech

Tick **Translate my speech**, pick a language under **Into**, and type in English: your listeners hear Japanese,
Mandarin Chinese or Polish. Translation runs on your PC with [CTranslate2](https://github.com/OpenNMT/CTranslate2)
and [SentencePiece](https://github.com/google/sentencepiece), only while the box is ticked. Each language's model
downloads once (a few hundred MB) and is converted on your PC to a smaller, faster format.

| Into | Model | Licence |
|---|---|---|
| Japanese | [FuguMT en-ja](https://huggingface.co/staka/fugumt-en-ja) by Satoshi Takahashi ([blog](https://staka.jp/wordpress/?p=413)) | CC BY-SA 4.0. The author publishes it for research purposes and gives no guarantee. |
| Mandarin Chinese | [OPUS-MT eng-zho](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-zho/README.md) by the University of Helsinki | CC BY 4.0 |
| Polish | [OPUS-MT eng-pol](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-pol/README.md) by the University of Helsinki | CC BY 4.0 |

Tags like `[laugh]` are never translated, and dictionary words keep their spelling. If a translation fails, RPTTS
speaks your English and says so. Voices that don't officially speak the target language try anyway (experimental
pronunciation). Translation is machine translation: it can be wrong.

## Updating

When RPTTS starts, it asks GitHub whether there is a newer release (unless you turned that off) and asks you before
installing it. To update without being asked, turn on **Install updates automatically** in
**Settings > General > About and updates**. An update:

- only runs if the downloaded installer's size and SHA-256 match what GitHub lists for it;
- keeps your voices, character voices and settings;
- sets up a voice engine or the character voices again only if the new version changed what they need (in a
  minimised window that doesn't take the keyboard from your game), and never sets up a part you haven't set up yet;
- opens RPTTS again when it is done.

You can also download a newer installer from [Releases](https://github.com/RennySilence/RPTTS/releases) and run it
over your copy.

## Uninstalling

Use **Windows Settings > Apps > Installed apps > RPTTS (Beta) > Uninstall** (or **Uninstall RPTTS** in the Start
menu folder). It removes RPTTS and everything its setup added (the voice engines' environments, Python and uv), then
asks whether to also delete your downloaded voices, imported character voices and settings. Choose No to keep them
for a reinstall. VB-CABLE is a separate program: uninstall it in Apps if you no longer need it.

## Where RPTTS keeps things

| What | Where |
|---|---|
| RPTTS, its voices and voice engines | `%LOCALAPPDATA%\Programs\RPTTS` (or the folder you chose); voices in `models` |
| Settings, character profiles, dictionaries, error log | `%APPDATA%\RTTS-Custom` |
| Voice engine setup logs | `setup-*.log` in the RPTTS folder |
| Installer log | `%TEMP%\Setup Log <date>.txt` |

## Only download RPTTS from here

The only official download is the [Releases](https://github.com/RennySilence/RPTTS/releases/latest) page of
**github.com/RennySilence/RPTTS**. Roblox tools are often re-uploaded with malware added, so don't download RPTTS from
Discord, YouTube or TikTok links, file hosts, download sites, Roblox games or other GitHub repositories.

Signs of a fake: it asks for your Roblox password, cookie or 2-step code, tells you to turn off your antivirus, costs
money, or comes as anything other than `RPTTS-Setup-<version>.exe`. **RPTTS never does any of that.** If you find a
fake, please [open an issue](https://github.com/RennySilence/RPTTS/issues).

## FAQ

**My antivirus flags it.** RPTTS reads what you type (only while it is started, and by default only while Roblox is
the active window), which is also what keyloggers do, so some antivirus programs are suspicious of it. The full source
is here for anyone to check.

**Roblox lags while RPTTS speaks.** Pick a lighter voice (see [Which voice should I pick?](#which-voice-should-i-pick)).
Resource Protection (Settings > General) warns you when the graphics card stays overloaded and suggests one.

**A voice engine says it isn't set up.** Run the installer again and tick it, or use the **Set up voice engines** or
**Set up character voices** shortcut in the Start menu. Its log is `setup-*.log` in the RPTTS folder.

**Something went wrong.** Most errors are saved in `%APPDATA%\RTTS-Custom\error.log`. If you report a bug, please
include that file (check it first: it can contain file paths of your PC).

**Can I keep the original RTTS?** Yes. RPTTS installs separately and never changes the original or its settings.

**Does it work on Mac or Linux?** No, Windows only.

## Known limitations (beta)

- Windows 10 or 11, 64-bit only. The installer isn't code-signed, so Windows SmartScreen warns about it.
- The best voices are large downloads and need an NVIDIA graphics card (Qwen3-TTS can't run without one).
- Chatterbox is no longer maintained upstream.
- Polish (and other languages a voice doesn't officially speak) is experimental pronunciation.
- Chinese or Japanese typed with an input method (like Pinyin) can't be read; type in English with translation on, or
  paste with Ctrl+V.
- Settings > Diagnostics > **Make report** only works when RPTTS runs from its source code. In the installed RPTTS,
  click **Open folder** and attach the newest files to your bug report instead.

## Links and licences

RPTTS's own code is under the [MIT licence](LICENSE), like RTTS. Everything below has its own licence; the voice
models are downloaded from their original sources, not redistributed, except the voices made for RPTTS.

| Project | Used for | Licence |
|---|---|---|
| [RTTS](https://github.com/RobloxTTS/RTTS) | The app RPTTS is built on | MIT |
| [Chatterbox](https://github.com/resemble-ai/chatterbox) ([Turbo](https://huggingface.co/ResembleAI/chatterbox-turbo), [standard](https://huggingface.co/ResembleAI/chatterbox), [Nano](https://huggingface.co/ResembleAI/chatterbox-nano)) | Chatterbox voices | MIT (code and models) |
| [Perth](https://github.com/resemble-ai/Perth) | Chatterbox's watermark | MIT |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | Chatterbox's decoder is adapted from it; RPTTS's streaming follows CosyVoice 2 | Apache-2.0 |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) ([model](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning), [voices](https://huggingface.co/kyutai/tts-voices)) | Pocket TTS | Code MIT; model CC BY 4.0; voices CC BY 4.0 or CC0, except Cosette and Jean: CC BY-NC 4.0 (non-commercial use only) |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) ([0.6B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice), [1.7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice), [1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base)) | Qwen3-TTS voices; the Base model's speaker encoder made the Heart, Turbo and Zoe profiles | Apache-2.0 |
| [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts), [qwen-tts-hf](https://pypi.org/project/qwen-tts-hf/) | Running Qwen3-TTS | MIT; Apache-2.0 |
| [RVC](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI), [rvc-python](https://github.com/daswer123/rvc-python) | Character voices (parts adapted in `rvc_worker`) | MIT |
| [HuBERT and RMVPE base models](https://huggingface.co/lj1995/VoiceConversionWebUI) | Character voices | From the RVC project |
| [PyTorch](https://pytorch.org) | Runs the voice engines and character voices | BSD-3-Clause |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2), [SentencePiece](https://github.com/google/sentencepiece) | Translate my speech | MIT; Apache-2.0 |
| [FuguMT en-ja](https://huggingface.co/staka/fugumt-en-ja) | Japanese translation | CC BY-SA 4.0 |
| [OPUS-MT / Tatoeba-MT](https://github.com/Helsinki-NLP/Tatoeba-Challenge) (eng-zho, eng-pol) | Mandarin and Polish translation | CC BY 4.0 |
| [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | Kokoro voices | Apache-2.0; MIT |
| [Piper](https://github.com/rhasspy/piper), [piper-voices](https://huggingface.co/rhasspy/piper-voices) | Piper voices | MIT; each voice's own licence (see its model card) |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | eSpeak, and pronunciation for Kokoro | GPL-3.0 |
| [Orpheus TTS](https://github.com/canopyai/Orpheus-TTS) ([GGUF](https://huggingface.co/unsloth/orpheus-3b-0.1-ft-GGUF)) | Orpheus voices; Orpheus's Zoe was also used for the Zoe profile | Code Apache-2.0; the model is built on Meta's Llama 3.2 (Llama 3.2 Community License): Built with Llama |
| [llama.cpp](https://github.com/ggml-org/llama.cpp), [SNAC](https://github.com/hubertsiuzdak/snac) | Running Orpheus | MIT |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Kokoro, Orpheus's decoder | MIT |
| [uv](https://github.com/astral-sh/uv), [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | Setting up the voice engines | MIT or Apache-2.0; Python's own licence |
| [VB-CABLE](https://vb-audio.com/Cable/) | The virtual microphone (separate, not included) | Donationware by VB-Audio Software |
| [Space Mono](https://github.com/googlefonts/spacemono) | The app's font (ships with it, `FONT-LICENSE.txt`) | SIL Open Font License 1.1 |
| [Inno Setup](https://jrsoftware.org/isinfo.php), [PyInstaller](https://pyinstaller.org) | The installer and the exe | Inno Setup licence; GPL-2.0 with an exception for built programs |

The voice engine folders (`tts_worker`, `rvc_worker`, `translate_worker`) each have a `THIRD_PARTY_NOTICES.md` with
the exact versions, commits and changes made.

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
