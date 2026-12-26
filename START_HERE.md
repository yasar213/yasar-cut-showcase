# Yasar Cut V3 — stream clipping and caption studio

## New in this update

- Renamed to **Yasar Cut** throughout the app.
- Custom clip duration: any whole number from **5 to 180 seconds**, including 30 and 50.
- **All qualifying moments** mode: scans the recording and returns candidates above your minimum signal score. This mode has no fixed clip-count cap. You can instead request Best 5/10/20/50/100.
- **Score filter** (0–100) and optional overlapping suggestions. Lower the filter to find more candidates; 0 also allows weak exploratory windows. More clips does not mean more viral clips.
- **Visual scene-change analysis** alongside audio energy, transcript hooks and available replay peaks. This detects structural cuts, not faces, emotions, jokes, game wins or full visual meaning.
- Embedded source video review; click the replay/clip timeline to seek. Search suggestions, sort by score or timeline order, select all/some, and load more results in pages.
- Manual cut creation and saved start/end edits. These edited times are also used by batch exports.
- Batch MP4 exports with optional caption template. Download individual clips or all rendered files as one ZIP. Batch captions use the initial transcript; refine speech accuracy in the individual caption studio first when needed.
- Optional automatic rendering of all found clips after scanning. The default keeps rendering off so you can review candidates before spending CPU/disk space.
- Re-analyze the saved source with new settings, without downloading the video again. Analysis itself is rerun. Stop requests are honored between stages/clips; a running FFmpeg step can finish first.
- A Git-backed permanent-install/update launcher, plus in-app update checking. **The GitHub repository is not connected yet. Live automatic updates are not enabled for this archive installation.**

## Stop downloading a fresh ZIP for every update

The recommended free setup is a **one-time Git installation on your Windows PC**, using a private GitHub repository for the app source. The same desktop shortcut opens every version, and its launcher checks and applies new versions before starting. Jobs and templates stay local.

This update includes the installer and updater, but a repository must first be created and populated. GitHub connection has been offered in chat. It is not a live update service yet, and this archive cannot pull future code until it becomes a Git installation.

After the repository is configured:

1. Install Git once: `winget install --id Git.Git --exact`.
2. Open `Install_Yasar_Cut.ps1` in PowerShell. It asks for **your own** HTTPS GitHub repository URL, clones the application into `%LOCALAPPDATA%\YasarCut`, and creates a desktop shortcut. Do not bypass Windows policy or security warnings; a manual `git clone` and shortcut to the launcher is an alternative.
3. For a private repository, authenticate Git through Git Credential Manager in your own browser. Do not put tokens in URLs or app files.
4. Copy your old `data` folder to the new installation if you want to keep existing recordings. Do this with both app instances closed. Browser-stored templates remain associated with the same localhost address.
5. Open **Yasar Cut** from the desktop shortcut. On future launches, it fast-forwards the configured repository and refreshes Python dependencies only if requirements changed.
6. Use **Check for updates** in the app to see whether a new source version is available. Close/reopen to apply; processing is not interrupted for installation.

Updates preserve untracked `data/`, `.venv/`, and `.yasarcut/` folders. Tracked local source edits block updates instead of being overwritten. No forced reset occurs. Offline update failures leave the installed source runnable; a new version with failing dependencies may still need repair. The prior commit hash is recorded in `.yasarcut/previous-commit.txt`; automatic rollback and signed desktop packages are not implemented. Only use a repository you control/trust.

A fully hosted version could update instantly, but YouTube extraction, FFmpeg encoding and speech-model inference need a suitable backend. The existing private preview is a UI demo and does not provide that compute service. No paid hosting has been provisioned.

Paste a completed YouTube recording link or upload a video, shortlist highlights, generate auto captions, choose an editable style, and export MP4 with animated captions burned in. No paid API, subscription or watermark; processing uses your PC, internet, electricity and disk space.

## Windows setup

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/ . Select **Add Python to PATH**.
2. In Windows Terminal install FFmpeg:
   ```powershell
   winget install --id Gyan.FFmpeg --exact
   ```
   Both `ffmpeg` and `ffprobe` must work in a fresh terminal. Use an FFmpeg build with the **libass** filter for styled caption export. Standard full Windows builds generally include it; check with `ffmpeg -filters` if export reports a missing `ass` filter.
3. For YouTube extraction, also install Deno:
   ```powershell
   winget install --id DenoLand.Deno --exact
   ```
4. Extract the ZIP into `Documents\Yasar Cut`. Double-click **Start_Yasar_Cut.bat**. First launch installs dependencies; subsequent launches update them only when requirements change.
5. Visit **http://127.0.0.1:8765** if the browser does not open. Keep the terminal running while processing. If the browser opens early, refresh once the server is ready.

If winget is unavailable, install FFmpeg using a Windows build linked from https://ffmpeg.org/download.html and add its `bin` folder to PATH. Reopen Terminal after installing Python, FFmpeg or Deno.

### Updating from V1

Stop the app first. Extract V3 over your existing app folder, preserving your `data` directory, then reopen the launcher. Dependencies are refreshed automatically. Existing finished recordings still work; old transcripts may have only segment timing. Use Auto captions to generate measured word timings for them.

## Your main workflow

1. Paste a completed YouTube video/stream link, or upload MP4/MKV/MOV/WEBM/M4V.
2. Choose clip count and length; run **Find my highlights**. The initial transcription uses the selected lightweight model for scanning the full recording.
3. Preview a candidate and adjust start/end seconds. Choose **Captions & templates** for a clip up to 180 seconds.
4. Open **Auto captions** in the right panel. Select the spoken language and model. Add exact names, brand names and technical terms in the glossary, then choose **Generate auto captions**.
5. Review the timed text. Amber marks indicate low model confidence, when that information is available. Confidence is a review hint, not a calibrated accuracy measurement.
6. Select a template. Change font, colours, position or animation. Preview the clip, correct the text, then **Export video** to render and download the styled MP4.

## Accuracy comes before styling

- Initial stream scanning defaults to Base. For the final short clip, **Medium** is the default accuracy-focused model; **Large v3** is available if your PC has enough RAM and time. **Small** is a faster CPU option. Larger models can improve difficult transcription, but are not guaranteed to be more accurate on every clip.
- Your Ryzen 5 5600GT can run CPU INT8 inference without a GPU. Medium/Large models may be slow and memory intensive. First use downloads each model; allow enough disk space and a stable connection. No processing-time or 100% accuracy guarantee is made.
- Choose **Tamil + English / mixed** for code-switched speech; this enables per-segment multilingual detection. Try explicit Tamil or English for recordings predominantly in one language.
- Glossary terms are recognition hints, not forced replacements. Check names, slang, numbers, accents and speech under music or overlapping speakers.
- The transcription task preserves speech rather than translating it into English.
- **Automatic conversational Thanglish romanization is not included in V3.** Tamil may be transcribed in Tamil script. English/Thanglish caption text can be typed, corrected, pasted, or imported from SRT/VTT. Natural Thanglish spellings require review.
- Existing measured word timings drive karaoke and highlighting. Editing text, splitting/merging, or changing cue start/end resets that cue to estimated word timing. Regenerate captions to obtain fresh measured timing, then make necessary corrections.

## Caption studio features

**12 editable templates:** Creator Pop, Lime Karaoke, Clean Documentary, Yellow Punch, Podcast Box, Neon Pink, Typewriter, Sport Impact, Quiet Serif, Word Spotlight, Slide Up, Top Headline.

**8 animations:** none, fade, pop, slide up, slide left, typewriter, word highlight, karaoke sweep. Entrance duration is adjustable. Animations affect burned-in MP4 exports, not only the browser preview.

**Style controls:** font family and uploaded TTF/OTF fonts, font size, bold/italic/uppercase, text colour, active-word colour, outline and shadow, background box colour/opacity, words per line, and horizontal/vertical position. Drag text on the canvas to move it. A single style applies to all cues in this editor. There is no arbitrary animation keyframe editor or separate per-word custom styling.

**Timing/text editing:** edit caption text and start/end seconds, seek/scrub, split at playhead, merge with next cue, add/delete cue, undo/redo (Ctrl+Z / Ctrl+Shift+Z outside text fields). Overlapping or out-of-bounds cues are rejected at export/import. Enter times relative to the selected clip, not the original stream.

**Drafts:** autosave in the current browser; Save draft also writes a project draft to your local app data. Download an editable JSON project for a portable backup. Imported custom fonts must also be uploaded in the destination project; JSON does not embed font binaries.

## Uploading your own templates

Use **Import template** for Yasar Cut JSON templates. The `examples/` folder contains 12 importable files to copy and customize. Save as template stores your current look in the browser; Template JSON downloads a reusable copy.

A template file has this envelope:
```json
{
  "format": "streamcut-template",
  "version": 1,
  "style": {
    "name": "My style",
    "font": "Arial",
    "size": 54,
    "animation": "word-highlight",
    "color": "#FFFFFF",
    "accent": "#D6F76C"
  }
}
```

Missing style settings inherit the first built-in template's defaults. Unknown fields, unsupported animations, invalid colours and unsafe font strings are rejected. Use the supplied files or export from the editor to retain every setting.

**CapCut proprietary templates/projects cannot be imported.** This is a focused independent caption editor, not full CapCut parity. SRT/VTT import is supported for text/timing. SRT exports contain no fonts, colours or animation; those are in the editable project and burned-in MP4. Styled ASS sidecars are also available from the local export-files API.

## Preview website versus local app

The hosted interface preview includes interactive templates, text/timing edits, animation preview, local video preview, font loading for that session, and JSON/SRT downloads. **It does not execute speech inference, YouTube downloads, or MP4 rendering.** Auto captions and burned-in MP4 exports run in the downloaded Windows app.

Browser fonts/layout and libass video rendering can vary slightly. Use a test export to confirm exact appearance. Installed fonts differ across computers; upload a font with the glyphs you need. For Tamil script, use a Tamil-capable font. Portrait exports keep the full scene over a blurred background at 720×1280. Original aspect ratio is also available. This version does not track faces.

## Highlight selection and YouTube access

The app ranks candidate windows using audio energy, English/Tamil speech hooks and density, visual scene changes, plus replay heatmaps when yt-dlp exposes them. Weights are normalized across available varying signals. It picks non-overlapping windows up to your count. The score is not a virality probability; visual jokes, game events, narrative structure and sentence boundaries are not understood. Review/edit cuts yourself.

Only completed stream recordings are supported. YouTube can block extraction or withhold replay metadata; every link is not guaranteed to work. Upload your authorized recording as a fallback. Restricted/private/paid/DRM content and active live streams are not supported. Video downloads target up to 720p where available.

The app processes one task at a time. Batch ZIPs duplicate the rendered MP4 bytes and can use substantial disk space. Full recordings can be large; use recordings you own or are authorized to edit. Your app binds only to localhost. It is not a hardened multi-user internet service; an iPhone cannot access the PC using the same localhost address.

## Troubleshooting

- **YouTube extraction failed:** update yt-dlp in the app environment: `.venv\Scripts\python.exe -m pip install -U "yt-dlp[default]"`. Or upload the recording.
- **Caption generation failed:** check model download connectivity, RAM and disk space; try Small or Base. A recording without an audio track cannot be analyzed.
- **No speech / wrong words:** select the actual spoken language, add names to the glossary, and review a short clip. Music and overlapping speakers are difficult.
- **Styled export failed:** verify FFmpeg includes `ass`, validate cue timings, and try a standard font. Keep caption text within the frame using size and words-per-line controls.
- **Dependencies inconsistent:** stop the app, delete `.venv`, then run the launcher again.
- **Disk full:** stop the app and delete unneeded project folders inside `data/`. Source videos, exports and drafts are stored there. Speech model downloads use a separate Hugging Face cache.
- **Interrupted processing:** after restart the job displays an error; finished projects remain. Start a new job to retry; partial processing does not resume.
- **Port occupied:** close the other app instance using port 8765.

## macOS / Linux

Install Python 3.11/3.12, FFmpeg (with libass), and preferably Deno. Run `bash start.sh`, then open http://127.0.0.1:8765 . Linux may require `python3-venv`.

## Validation and limits

In the app environment install `requirements-dev.txt`, then run:
```bash
python -m unittest discover -s tests -v
```

The tests exercise real upload/ranking/export, all eight subtitle animation render paths, visible pixels in rendered videos, landscape/portrait MP4s, subtitle timing, schema rejection, glossary request wiring, and draft persistence. The speech-worker test substitutes a known transcript to isolate timing and data flow; **real model inference/accuracy, live YouTube extraction, and Windows installation have not been verified in the development environment**. Browser checks cover template selection and editor controls. No measured transcription-accuracy claim is made.

Upstream: https://github.com/yt-dlp/yt-dlp · https://github.com/SYSTRAN/faster-whisper · https://ffmpeg.org/documentation.html · https://aegisub.org/docs/latest/ass_tags/ . Third-party code/model/font licenses apply; binaries and model weights are not bundled.
