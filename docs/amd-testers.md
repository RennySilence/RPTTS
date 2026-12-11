# Testing RPTTS 0.9.3 AMD Experimental

Thank you for helping. RPTTS can now run its voices on AMD Radeon graphics cards, but its author has no AMD card:
everything was built for the Radeon RX 9060 XT 8 GB and checked only in simulation and on an NVIDIA card. **You are
the first people to run it on AMD hardware.** Your reports decide what works, what gets fixed and what stays.

**RPTTS 0.9.3 AMD Experimental** is a test build, published as a **pre-release** on the
[Releases](https://github.com/RennySilence/RPTTS/releases) page beside the regular RPTTS 0.9.3. **It is for people with
an AMD Radeon graphics card who want to help test.** Everyone else should install the regular RPTTS (the release
marked *Latest*): it has the same experimental AMD support, without the test build's extras below.

The test build has everything the public RPTTS 0.9.3 has (all voices,
translation, character voices, filters, the tutorial ...) and works on any PC, plus the experimental AMD parts. It
differs from the public RPTTS in four ways:

- It **installs beside your RPTTS**, not over it: its own folder (`RPTTS-AMD`), its own settings
  (`%APPDATA%\RPTTS-AMD`), its own Start menu folder and desktop shortcut (**RPTTS AMD Experimental**) and its own
  entry in Settings > Apps. Your RPTTS keeps working exactly as before, and installing, updating or uninstalling one
  never touches the other.
- "AMD Experimental" follows the version number everywhere (window header, Settings, reports), so every report says
  which build it came from.
- It **doesn't check for updates or update itself**, and public RPTTS updates never touch it.
- On a PC with an AMD card, its installer ticks the AMD parts for you.

## Can my PC take part?

| Your card | What you can test |
|---|---|
| Radeon RX 9070 / 9070 XT / 9070 GRE, AI PRO R9700 | everything |
| Radeon RX 9060 / 9060 XT / 9050, AI PRO R9600D (the reference card) | everything |
| Radeon RX 7900 XTX / XT / GRE, PRO W7900 / W7800 | everything |
| Radeon RX 7800 XT / 7700 XT / 7700, PRO W7700 | everything |
| Radeon RX 7600 / 7600 XT / 7650 GRE, laptop RX 7600M / 7700S, PRO W7600 / W7500 | everything |
| Ryzen integrated graphics: Radeon 780M / 760M / 740M, 890M / 880M, 8060S / 8050S, 860M / 840M / 820M | everything, but they share the PC's memory with the game: expect it to be tight |
| Older Radeon cards (RX 6000, RX 5000, Vega) | Kokoro on the graphics card only |

You also need:

- Windows 10 or 11, 64-bit.
- **AMD Software: Adrenalin Edition 26.11.2 or newer** (AMD tested its PyTorch for Windows with 26.11.2). Update it
  from amd.com before installing if yours is older.
- No NVIDIA graphics card in the same PC (if there is one, RPTTS uses it and the AMD parts aren't offered).
- 8 GB of graphics card memory for Chatterbox or Qwen3-TTS.
- **Downloads during setup** (measured): all four AMD parts together about **2.5 GB** (AMD's PyTorch and ROCm runtime,
  1.7 GB, download once for all of them); one ROCm part on its own about 1.8-1.9 GB; Kokoro on the graphics card
  about 60 MB. Voice models download later in RPTTS, the first time you pick one (Chatterbox Turbo 3 GB, Qwen3-TTS
  1.7B 4.5 GB, 0.6B 2.5 GB).
- **Disk space** (measured): all four AMD parts together about **6.3 GB**; one ROCm part on its own about 5 GB;
  Kokoro on the graphics card about 175 MB; plus the voice models.

## Installing

1. Download `RPTTS-Setup-0.9.3-AMD-Experimental.exe` from the **RPTTS 0.9.3 AMD Experimental** pre-release on
   [github.com/RennySilence/RPTTS/releases](https://github.com/RennySilence/RPTTS/releases) (the only official
   download). Its SHA-256 is on the release page and in the `.sha256` file beside it (PowerShell:
   `Get-FileHash .\RPTTS-Setup-0.9.3-AMD-Experimental.exe`). Windows SmartScreen may say the file isn't commonly
   downloaded: More info > Run anyway.
2. Run it and pick a folder for the test build (the default, `...\Programs\RPTTS-AMD`, is fine; it needs space for
   the AMD parts). It can't go in your RPTTS's folder: the installer says so if you try. Running it again later
   updates the test build in its folder.
3. On the components page the setup type is **Custom**, with the usual processor voices and **Experimental: AMD
   graphics card** ticked: Kokoro on the graphics card (DirectML), and on a Radeon RX 9000 / 7000 card or a listed
   Ryzen graphics also Character voices for AMD, Chatterbox for AMD and Qwen3-TTS for AMD. Untick a part you don't
   want to test; click a part to see what it is and its sizes. (The AMD parts are only shown on a PC with an AMD card.)
4. The Ready page shows how much setup will download. Let it finish: the AMD parts download from AMD's server
   (repo.amd.com) and can take a while; **Show details** shows what it is doing.

If a part fails to set up, the installer says which one and where its log is (`setup-amd-<parts>.log` in the test
build's folder). Please send that log. You can try again later from the test build: Settings > Models and Languages >
Show: Voice engines > Install.

### The first start

If your RPTTS is installed (or has settings on this PC), the test build asks once, before its window opens, whether
to start from what you have:

- **Copy my settings, character profiles and dictionaries**: a copy, so changes you make in the test build stay in
  the test build (and the other way round). Your RPTTS's update choice isn't copied: the test build never updates.
- **Use my imported character voices and downloaded voice models**: shared with your RPTTS on disk, so they take no
  extra space (Windows "hard links": one file with two names). Each RPTTS can still delete or download again its own
  copy without affecting the other. If the test build is on another drive than your RPTTS, only the character voices
  are copied, and voice models download again when you pick them.
- **Start fresh** copies and shares nothing.

Your RPTTS's files are only read. The AMD parts (and the RVC base models they need) are always the test build's own.

## Choosing a voice engine

Settings > General > Experimental > **Use my AMD graphics card** must be ticked (it is on by default). Then pick a
voice model in RPTTS's main window as usual; RPTTS runs it on the AMD card when its AMD part is installed:

| Voice model | Runs on | AMD part |
|---|---|---|
| Kokoro Best, Kokoro Faster | the graphics card through DirectML (any DirectX 12 Radeon) | Kokoro on the graphics card |
| Chatterbox Turbo, Standard, Nano | the graphics card through AMD's ROCm | Chatterbox for AMD |
| Qwen3-TTS 1.7B, 1.7B int8, 0.6B | the graphics card through AMD's ROCm | Qwen3-TTS for AMD |
| Character voices (RVC), on top of any voice | the graphics card through AMD's ROCm | Character voices for AMD |
| Orpheus | the graphics card through Vulkan (built in, nothing to install) | none |
| Pocket TTS, Piper, eSpeak | the processor, as on every PC | none |

Settings > Models and Languages > Show: Voice engines lists the AMD parts, whether they are installed and their size.

## Recommended models

- **Start with Kokoro Best**: the quickest check that the card works (a small model, about 175 MB for its helper).
- **Chatterbox Turbo**: the author's everyday voice, expressive, with sound tags such as `[laugh]`; about 3.5 GB of
  card memory. Try it with a character voice too.
- **Qwen3-TTS 1.7B (the standard one)**: the most natural voices and the speaking tones; about 4.8 GB of card memory.
  On an 8 GB card that is tight beside a game: **Qwen3-TTS 0.6B** needs less.
- **Not Qwen3-TTS 1.7B int8** for normal use on AMD (see Known limits): test it once to compare, that's all.
- On Ryzen integrated graphics: Kokoro on the graphics card, or Pocket TTS on the processor.

## What to try

1. Open RPTTS and check the header says **0.9.3 AMD Experimental**.
2. **Kokoro Best and Kokoro Faster**: type a few messages. They should start sooner than on the processor and sound
   the same. Untick Use my AMD graphics card to compare with the processor, then tick it again.
3. **Chatterbox Turbo** (download it when RPTTS asks): a few messages, also with `[laugh]` or `[sigh]`.
4. **Qwen3-TTS 1.7B**: a few messages, and one with a speaking tone. Then **1.7B int8** for comparison: say whether
   it speaks with gaps (expected for now).
5. **A character voice** (RVC) on top of Chatterbox Turbo or Kokoro.
6. Switch between models a few times; each switch should finish without RPTTS freezing.
7. If you can, play Roblox while it speaks and note your FPS with and without RPTTS speaking.

The first message after setting up can take much longer (AMD's MIOpen tunes its kernels once and keeps the results
in `%APPDATA%\RPTTS-AMD\miopen`); the next ones should be quick.

## Diagnostics

**The AMD check (please run it once, after downloading the voice models you want to test).** Start menu > RPTTS AMD
Experimental > **Check the AMD graphics card**. It opens no window and plays nothing: it loads each AMD part you installed with the
voice models you already downloaded (it never downloads anything), makes three short sentences with each and measures
load time, time to the first audio, speed and card memory; Kokoro on the processor is measured too, for comparison.
At the end a folder opens with `amd-check-<date>.json`. It holds your graphics card's model, the driver version, the
measurements, error messages and the voice helpers' log lines from the check: nothing you typed, and no file paths or
Windows user name.

**A diagnostics report (optional, for real play).** Settings > General > Diagnostics > tick **Record performance
diagnostics**, play a while with RPTTS speaking, then **Make report**. It records timings and memory only, never chat
text.

**Logs, if something failed.** In `%APPDATA%\RPTTS-AMD`: `tts-worker.log` and `error.log` (they may contain file
paths: look through them first if that matters to you); in the test build's folder: any `setup-amd-*.log`.

## What to send back

Post your results in the official RPTTS Discord (the link is in RPTTS: Info & guides > Help & Support), or open an
issue on [GitHub](https://github.com/RennySilence/RPTTS/issues) with "AMD" in its title. Please include:

- The `amd-check-<date>.json` file.
- Your card, the Adrenalin version, and how the voices sounded and felt: delays, stutters, crackles, anything wrong
  in the voice compared with the processor.
- Your Roblox FPS with and without RPTTS speaking, if you checked.
- If something failed: the message RPTTS showed and the logs above.
- Optionally the diagnostics report.

## Known limits

- **Qwen3-TTS 1.7B int8 is slower than real time on AMD for now.** Its fast int8 code is written for NVIDIA cards
  only; on AMD it runs PyTorch's general int8 path instead. On a similar NVIDIA card that path made speech at only
  0.57-0.73x real time (the NVIDIA code: 1.84-2.54x), so on AMD it will pause mid-sentence. It still uses less card
  memory. Use the standard 1.7B or 0.6B until an AMD version of the int8 code exists.
- Nothing has run on an AMD card before this test: a part may fail to load, be slow, or sound wrong. Chatterbox and
  Qwen3-TTS use a speed-up (CUDA graphs) that has never been tried on AMD's Windows PyTorch; if one of them fails to
  load or hangs on loading, please report it (with the logs).
- The first messages after setting up are slow while MIOpen tunes its kernels (see above).
- On a laptop or PC with Ryzen integrated graphics and a Radeon card, the card order can confuse AMD's software
  (AMD issue #9339): if the voices run slowly, say so in your report.
- AMD's driver can move idle card memory around (AMD issue #7221): a short pause on the first message after a long
  break is expected.
- Resource Protection (the graphics card overload warning) reads Windows' graphics memory counters on AMD; the
  hardware slowdown warnings NVIDIA cards give don't exist there.
- Kokoro on the graphics card is about 4% louder than on the processor, and Kokoro Faster's lines can be about 1%
  longer or shorter: both are expected.
- The new AMD texts in RPTTS are in English only.
- **Run one RPTTS at a time.** With both open, both speak your chat messages (each warns you when it sees the other).
  They share VB-CABLE, which is fine.
- **Shared voice models:** close the other RPTTS before uninstalling either one or a voice model in Models and
  Languages. Windows can't delete a file that the other RPTTS has open, so it would stay behind (harmless; delete it
  later).
- A new graphics card of another family later means the AMD parts download their card-specific files again.

## Turning it off, going back

- Untick Settings > General > Experimental > **Use my AMD graphics card**: every voice goes back to exactly what it
  does on a PC without the AMD parts.
- To remove the AMD parts: Settings > Models and Languages > Show: Voice engines > Uninstall.
- When the test ends: Start menu > RPTTS AMD Experimental > **Uninstall RPTTS AMD Experimental** (or Settings > Apps).
  It asks whether to delete the test build's voices and settings too; either way your RPTTS and its voices stay as
  they are, the shared ones included. Settings you changed in the test build don't carry back to your RPTTS.
