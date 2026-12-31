# FrameFetch personal build

Open index.html in desktop Chrome for HTTPS media files with CORS access. This mode reads the original file and writes to the chosen location. Keep the tab open.

## Desktop mode for macOS

Use only with permission to download the source. Install Python 3.10 or newer, FFmpeg and Deno. On a Mac already using Homebrew, run the following inside the extracted project directory.

```sh
brew install python ffmpeg deno
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U 'yt-dlp[default]'
python framefetch.py
```

On later launches use `.venv/bin/python framefetch.py`. Keep Terminal running. Press Ctrl+C after downloads finish. Only this computer can access the companion. Never forward its port. The browser contacts YouTube via the local companion for individual YouTube links. No cloud relay or account cookies are configured.

Choose an offered height or highest available. MKV is used for separate tracks. Combined streams retain their original container. Clip boundaries can vary by keyframe. Two jobs run at once. Live recording starts from the available live edge. Stop requests graceful interruption, which can leave partial files. Check Downloads/FrameFetch for each job. Allow room for both tracks and the merged output. No fixed duration limit is configured. Network failures, sleep, free space and source restrictions can interrupt jobs. No guaranteed recovery, private videos, DRM. Standalone HLS/DASH playlists are unsupported. Progress is tab-local. No public hosting is configured.

## Queue and recovery

Desktop history, including video IDs and titles, stays in Downloads/FrameFetch/.history.json. Remove this file with the companion closed to clear it. Keep one instance open. Scheduled jobs require the Mac to be awake and the companion running. Future schedules restore on restart. Missed jobs show as interrupted. An upcoming broadcast without available formats can be scheduled after a failed analysis. The live worker may keep waiting until stopped.

Pause suspends an active non-live process. Ordinary desktop transfers retry twice after failure and request partial continuation when the source allows it. Live gaps cannot be reconstructed. Resume after interruption may restart a file. Direct browser downloads only pause within the tab and can time out. Browser history is tab-only.
