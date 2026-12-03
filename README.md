# Pip!Synthesizer (pip_synth)

An UTAU-style voice synthesizer for Python (PySide6): multiple tracks, piano roll, voicebanks in folders or
encrypted (`.chrvoice`) files, and `.chrproject` projects. It uses the **phrase-based PSOLA** engine
(experimental, custom-built) by default; it can also use a UTAU-compatible external resampler, which is no
longer included with the program.

## Trained voices for CeVIO
`hts_tool.bat` (or `python hts_tool.py`) replaces HtsToolGui.exe: it inserts a trained voice (`.htsvoice`,
for example `dudu`) into an original CeVIO `.tsvoice` file while preserving the CeVIO voice trees. It is also
available through `python -m tsdevkit transplant` and in the **Transplant (CeVIO)** tab of TSDevKit.
For details, see `vendor/TSDevKit_docs/README.md`.

## Install and run
    python -m pip install -r requirements.txt
    python tools/make_demo_voicebank.py demo_voicebank   # optional: test voicebank (a, i, o, u)
    python main.py

## Interface
- **Animated splash screen** at startup, containing only sound waves and a progress bar (it can be disabled
  in Settings). It does not show the singer's image; that appears in the editor beside the transport display.
- **Open/import MIDI and UST**: **File → Open…** (Ctrl+O) opens `.chrproject`, `.mid`/`.midi`, and `.ust`
  (UTAU) files in a new project. **Import MIDI / UST into this project…** (Ctrl+I) adds tracks to the open
  project. Files can also be dragged into the window. Each track contains a single voice (chords keep the
  highest note and overlaps are trimmed). Percussion channels are ignored. MIDI karaoke lyrics are used.
- **Main menu** (Ctrl+M returns to it): **Home** (new/open/continue, recent projects), **Projects**,
  **Singers** (import a voicebank folder — UTAU or DiffSinger — or `.chrvoice`, encrypt it, or set it as the
  default singer), and **Settings** (themes, language, splash screen, animations).
- **Editor**: transport bar with an LCD display (time, measure, BPM, time signature, snap) and the singer
  portrait; **tracks** on the left (name, M/S, volume; double-click or right-click for properties: color,
  singer, volume, pan) with each track's **parts** along the timeline; **piano roll** below (lines colored
  by note, with other tracks shown as ghosts).
- Each track has its own singer; mute, solo, volume, and pan are included in the stereo mix.
- **Themes**: Night, Light, Sakura, Cyan, and Classic (gray + orange), also available under **View → Theme**.
- **Languages**: Portuguese and English, under **Settings → Language** or **View → Language**. The change
  is applied after restarting (the program offers to restart immediately). To add a language, copy
  `core/i18n_en.py` (`{Portuguese text: translation}`), register it in `core/i18n.py`, and run
  `python tools/check_i18n.py`.
- Icons (menu, transport, locks) are drawn as vectors using the theme color; no emojis are used.

**What's new**: the “What's New in This Update?” window opens automatically once per version and can be
reopened from **Help → What's New** or through the button below the Home sidebar. For the next version,
edit `releases()` in `ui/whatsnew.py` (and `VERSION` in `ui/splash.py`).

Shortcuts: Space (play/stop), Ctrl+N/O/S, Ctrl+Shift+S, Ctrl+Shift+E (export WAV), Ctrl+T (new track),
F2 (track properties), Ctrl+L (insert lyrics), Ctrl+E (engine), Ctrl+Z (undo).

**Piano roll – tools and selection**
- **Brush** (B): click to create a note; drag to extend it. **Select** (V): click a note, or drag over an
  empty area to select multiple notes.
- Ctrl/Shift-click adds or removes notes from the selection; dragging moves the entire group (position and
  pitch); dragging the right edge stretches all selected notes. Esc clears the selection; Delete or a
  right-click deletes selected notes.
- Ctrl+A selects everything. Ctrl+C/Ctrl+X/Ctrl+V copy, cut, and paste (also available in the **Edit** menu
  and across tracks). Pasting occurs at the green start marker (click the ruler); if the same notes already
  exist there, the notes are pasted immediately afterward.
- ↑ / ↓ moves selected notes up or down by one semitone; with Shift, by one octave.

Getting started: **Singers** → import the voicebank folder → **Set as Default Singer** →
**New Project** → click/drag on the grid to create notes → double-click for lyrics → Space.

## Voicebank (folder)
`wavs` + `config.ini` (or `oto.ini`). Lines use the UTAU format:

    file.wav=alias,offset,consonant,cutoff,preutterance,overlap

Optional metadata can also be placed at the top:

    [Voicebank]
    name=Name
    author=Author
    description=Text

`character.txt` (name=) and `image.png`/`icon.png` (portrait) are also read.
Supported encodings: UTF-8, Shift-JIS, CP1252.

## .chrvoice
Folder → ZIP → AES-256-GCM (key derived through scrypt). The header (name, author, and description) remains
plain text but is authenticated; the contents are decrypted only in memory (there is no option to decrypt
them into a folder). With a password, this is secure; without one, an embedded key is used for obfuscation
only.

## .chrproject
JSON containing `tempo`, `beats_per_bar`, `singer_name`, `singer_path`, and `notes`
(`start`/`length` in beats, MIDI `pitch`, and `lyric`).

## DiffSinger (experimental)
Import a DiffSinger folder in OpenUtau format (containing `dsconfig.yaml`, `phonemes.txt/json`,
`acoustic.onnx`, and optionally `dsdict.yaml`) under **Singers → Import Folder**. The program recognizes it
as a `[DiffSinger]` voicebank. The vocoder must have the **same name** requested by the voicebank in
`dsconfig.yaml` (`vocoder:`). Each voicebank works best with the vocoder it was trained with (use
`tools/diagnose_diffsinger.py` to inspect the phoneme and vocoder configuration).

**Variance models (experimental).** If the voicebank contains `dsdur/`, `dspitch/`, and/or `dsvariance/`
folders (each with `dsconfig.yaml` and `linguistic.onnx`, plus `dur.onnx`, `pitch.onnx`, or
`variance.onnx`), it may use the following optional models:
- **Duration** (`dsdur`): determines how consonant inputs are timed and how the main part of the syllable
  is distributed. The vowel still begins at the start of the note.
- **Pitch** (`dspitch`): replaces the base curve (note + portamento) with an expressive pitch curve. Vibrato
  and the drawn pitch curve are added on top.
- **Parameters** (`dsvariance`): predicts energy, breath, voicing, and tension, which are passed to the
  acoustic model if it provides these inputs.

Project options (`engine`) include `ds_variance` (general variance switch; disabled means behavior without
variance), `ds_var_dur`, `ds_var_pitch`, `ds_var_params` (all enabled by default), and `ds_pitch_expr`
(pitch expression).

### Rendering parts and background processing
- **By phrase:** DiffSinger renders one phrase at a time (split at pauses of at least 0.6 seconds; phrases
  longer than approximately 14 seconds are cut at the first short pause). Each phrase is cached in
  `~/.pip_synth/cache` based on the project and voicebank.
- **Playback from the middle:** when starting playback from a measure, phrases that end before that point
  are not rendered.
- **Automatic background processing:** 1.5 seconds after editing stops, the program fills the cache
  automatically (DiffSinger phrases and external resampler notes), with low priority and starting with the
  text closest to the current playback position.

## Pitch editing
The **Pitch** bar below the piano roll draws the tuning curve for the current track (±300 cents relative to
the note). Left-click creates a curve; right-click erases. **Clear** removes everything. Ctrl+Z continues
to undo other edits normally.

## oto.ini cutoff convention
As in UTAU, `cutoff > 0` is the distance in milliseconds from the end of the WAV file; `cutoff < 0` is
the length in milliseconds of the usable region starting at the offset; `0` means continue to the end.
When using an external resampler, the consonant always uses the oto value and, if the previous note is
short, shortening is performed through velocity (as in UTAU) instead of changing the consonant.

## Cache and performance (external resampler)
Notes are rendered in parallel (one resampler executable per CPU core, up to 8), and each note is stored in
`~/.pip_synth/cache`. When playback begins, only new or modified notes are sent to the resampler; all
others are loaded from disk. The cache key includes the resampler, source WAV file, pitch, duration, oto
settings, flags, and tempo, so changing any of them rerenders only the affected data. Encrypted voicebanks
(`.chrvoice`) never use the disk cache. The cache limit is 1 GB (least-recently-used entries are deleted).
In **Edit** and **Settings / Engine** (Ctrl+E), the commands **Open Cache Folder** and **Clear Cache** are
available.

## Engine tab (phonemizer and resampler)
Audio is generated in two steps, which can be changed at any time (and are stored in `.chrproject`):

**Phonemizer** – converts the lyrics of each note into samples from the voicebank
- **CV (romaji ↔ kana)**: one sample per note; accepts `ka`, `か`, `カ`, and variants (such as
  `shi`/`si`, `chi`/`ti`…).
- **Direct**: alias = lyrics exactly as written.
- **VCV**: `a ka` (previous vowel + CV), `- ka` at the beginning of a phrase.
- **CVVC**: CV plus the VC sample (`a k`) before the next consonant; `a R`/`a -` at the end.
- Alias prefix/suffix for multi-pitch banks (for example, ` A3`).

**Resampler** – generates the audio. Phrase-based PSOLA is used by default (custom engine, NumPy/SciPy only),
and it is still experimental and unstable.
- **External (UTAU-compatible)**: calls an `.exe` using the UTAU protocol for each note. The program does not
  include any resampler: specify your own executable path or place a `resampler.exe` in the `resampler/`
  folder (it is included in the PyInstaller `.exe` when building).
  Pitch curves are not supported: the program's portamento and vibrato are not applied. It only runs on
  Windows (on Linux/macOS, `wine` is used).
- **Phrase-based PSOLA** (experimental): uses actual periods from the recording (TD-PSOLA), making the
  timbre sound natural. Connected notes share the same pitch curve and markers, with continuous portamento
  (S-shaped transition), phase crossfades, optional vibrato, and humanization (natural pitch variation).
  **Match volume across samples** (0–1, default 0.7) adjusts each sample toward the typical volume of the
  bank to prevent level jumps between samples recorded at different intensities.
  Long vowels are stretched by moving through the middle of the sample forward and backward.
- **Note-by-note PSOLA** (experimental): classic mode with audio crossfades.
- **Phrase-based WORLD** and **Note-by-note WORLD** (`pyworld`, optional): separate engine implementations
  in `core/world_engine.py`.
  WORLD is a vocoder: it analyzes each sample into pitch, spectral envelope, and aperiodicity, then
  synthesizes it again at the requested pitch. This allows timbre to survive large pitch jumps and supports
  formant shifting and breath control. It sounds more vocoder-like than PSOLA. In phrase mode, connected
  notes share the same pitch curve and the spectrum transitions between notes through interpolation
  (without audio crossfades); in note mode, audio crossfading is used. Portamento, vibrato, humanization,
  volume, and **join notes** from the **Transitions and Naturalness** group apply to both PSOLA and WORLD.
  The **WORLD** group contains options specific to this engine:
  - **Pitch analysis**: **Fast** (default) uses the program's YIN implementation refined with StoneMask;
    **DIO + StoneMask**; or **Harvest** (the most accurate, but the first rendering is significantly slower).
    Analysis of each sample is kept in memory and is performed only once per session.
  - **Breath** (0–200%, 100 = original): scales aperiodicity only in voiced frames.
  - **Formants** (±12 semitones): shifts the timbre without changing pitch.
  If `pyworld` is not installed, WORLD engines appear disabled in the list. Older projects that used a WORLD
  engine reopen normally (if `pyworld` is missing, rendering reports an error and you can simply choose
  another engine).
- PSOLA limitation: it works best when the requested pitch is close to the pitch at which the sample was
  recorded (up to approximately ±5 semitones). For larger differences, use multi-pitch samples
  (alias suffixes).

To add a custom phonemizer or resampler, create a class in `core/phonemizers.py` or `core/resamplers.py`
and register it in `PHONEMIZERS` or `RESAMPLERS`; it will appear automatically in the Engine tab.

## Diagnostics
    python tools/diagnose_voicebank.py "voicebank_folder"

Lists, by alias, how much voice/pitch was detected in the samples.

    python tools/selftest.py

Synthesizes a test voicebank using the PSOLA engine (and WORLD engines if `pyworld` is installed) and
checks whether the output pitch matches the notes.

    python tools/check_i18n.py

Checks whether all interface strings have English translations.

    python tools/ustx_to_chrproject.py project.ustx

Converts an OpenUtau project (requires `pip install pyyaml`).

## Windows: open and build the executable
- **`iniciar.bat`** – double-click: installs missing dependencies (`requirements.txt`, `pyworld` for the
  WORLD engine, and NNSVS support if missing) and launches the program.
- **`instalar_world.bat`** – installs `pyworld` (used by `iniciar.bat` and `build_exe.bat`). It tries a
  precompiled version first; if none is available for the current Python installation, it installs
  Microsoft's C++ compiler (Build Tools) and builds it. `pyworld` is intentionally not included in
  `requirements.txt`: if compilation fails, the rest of the installation should not be affected. If
  installation fails, the program will still open without WORLD and will not retry automatically. To try
  again manually, run `instalar_world.bat force`.
- **`build_exe.bat`** – double-click: generates `dist\pip_synth\pip_synth.exe` (PyInstaller, complete folder;
  distribute the entire folder). It installs `pyworld` before compilation, so WORLD is included in the
  executable.
- Unexpected errors are saved in `%USERPROFILE%\.pip_synth\crash.log` and displayed in a dialog.

```
