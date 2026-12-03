# HackOn Photo & Video DeDupe — Help

A friendly guide to using the app.

## What it does
Finds duplicate and leftover photos, movies and TV in your library, shows them in a retro
green-screen web page, and moves the extras you choose into a `_review` folder — **nothing is
deleted without you**, and every move can be undone. It works on its own, or smarter when you
connect Radarr, Sonarr, Whisparr, Lidarr, and a media server (Plex or Jellyfin).

## The pages
- **PHOTO SCAN** — pick a folder (local or a network share like `\\nas\Photos`) and scan it for
  duplicate photos and videos.
- **MOVIES / TV** — cross-check your library against Radarr / Sonarr to find extra copies and stray
  folders, or **SCAN FOLDER** to scan any folder of movies/TV with no library manager. Once you connect
  **Whisparr**, an **ADULT** tab appears; connect **Lidarr** and a **MUSIC** tab appears; connect **Mylar3** and a **COMICS** tab appears, each working the same way.
- **SETTINGS** — pick and connect your apps and set options. Sections run media server first, then the Movies, TV and Music library managers; the experimental **Adult** and **Comics** integrations sit under a clearly-marked **Integration testing (use with caution, bugs are expected)** banner. (First run also offers to discover your servers. This tab used to be called Setup; old `/setup` links still work.)
- **ERRORS** — appears only if something went wrong; lists anything logged on this computer.

## Photo scan, step by step
1. On **PHOTO SCAN**, type or BROWSE to a folder, then **RUN SCAN**.
2. Watch the scan "theater" run. When it finishes, the **Summary** and **Results** appear.
3. In each group, the best copy is marked. Click **[X] KEEP / [ ] MOVE** to choose what to keep.
   A group with nothing kept is skipped — you can never move every copy by accident.
4. Press **MOVE** to move the unticked files into `_review`. Press **UNDO** to put the last batch
   back exactly where it was.
5. **Empty folders** — a section lists any folder under your scan with no photos or videos.
   Completely empty ones are ticked for you; folders that still hold other files are shown so you can
   decide. **DELETE SELECTED PERMANENTLY** removes the ticked ones (**THIS HAS NO UNDO**).
   
## (the "Trace") If a Photo file was moved or renamed after a scan recovery can be attempted.
Open a photo that's since moved and the app runs **TRACE.EXE**: it sweeps the scanned folder to
find the file again (by timestamp, picture fingerprint or exact match), shows it, and offers to
**RECOVER** — which just updates where the results look. No files are moved by a trace.

### Kinds of match
- **Exact duplicates** — byte-for-byte identical files.
- **Copies** — the same photo re-saved/resized; the highest-resolution one is kept by default.
- **Similar shots** — burst/near-identical shots; nothing is pre-selected, you choose.

## Movies & TV
With Radarr/Sonarr connected, the app knows exactly which file each movie/episode "really" is, so
it can tell real copies from leftovers.

**No Radarr/Sonarr?** Use **SCAN FOLDER** to scan any folder of movies or TV directly — it finds the
same title in several files, byte-identical files, and (movies) several videos in one folder; you
choose what to keep. When a media server is connected, one-click **library-folder shortcuts** let
you scan a Plex or Jellyfin library folder without typing a path.
- **Extra copies** — other video files in a tracked folder. The tracked file starts as KEEP.
- **Not checked** — movies/shows whose folder in Radarr/Sonarr is outside every mapped root folder
  (usually an old location). Each row shows whether the app says it has a file, and any matching
  folder found in your library folders (even an empty one). **REGISTER...** lets you pick the folder
  where the files really are; the app points Radarr/Sonarr at it, rescans, and reports **[VERIFIED]**
  when a file there is tracked. No files move. **REMOVE ENTRY** removes the stale entry from
  Radarr/Sonarr (files are never deleted, but its history and settings for it are lost, and UNDO can't
  bring it back; add it again in Radarr/Sonarr if needed). **SEARCH FOR DOWNLOAD** asks Radarr/Sonarr to
  search its indexers for a release, waits, and reports whether anything went into its download
  queue. A download goes into the folder the app has for the title, so use REGISTER first if the files
  already exist elsewhere. All three need a scan made with this version.
- **Stray folders / loose files** — folders or files that belong to no movie/episode. Each shows
  where it is (**AT:** its full path) and, when known, where Radarr/Sonarr keeps the real copy, so
  you can decide what to do. Tick to move.
- **Empty folders** — their own section, listing folders with no video. Folders that match a movie or
  show in Radarr/Sonarr show the match with a **SEARCH FOR DOWNLOAD** button (same search as under Not
  checked; the download goes to the folder the app has for that title, which may not be this one).
  Completely empty ones are pre-ticked; folders that still hold files (posters, `.nfo`) are shown and left unticked.
  **DELETE SELECTED PERMANENTLY** removes the ticked ones (**THIS HAS NO UNDO**).
- **Two move options** — **MOVE → DEFAULT** sends ticked items to the per-app default move folder
  (set in **Settings > Options**; when it's blank they go to a `_review` folder inside each root, with
  `_review/*` added to `.plexignore`, or an `.ignore` file for Jellyfin). **MOVE TO LOCATION…** browses to a folder to relocate a stray
  (for example to fix the library). Radarr/Sonarr and your media server (Plex or Jellyfin) rescan after either; **UNDO** puts the last
  batch back.
- **Fast byte-identical check** — for files over 100 MB the scan compares the first and last 50 MB
  (smaller files are read in full), so large libraries over a network scan quickly. A match found
  this way is flagged **"likely identical -- not fully verified"**, with a **VERIFY (FULL HASH)**
  button that reads the whole files to confirm (or shows which ones actually differ). It streams to
  the scan theater and shows a time estimate.
- **SWAP** — replaces the file Radarr/Sonarr tracks with a better copy and makes the app register it.
  Press **SWAP** beside an untracked extra copy, or beside a **stray folder or loose file** that
  matched a movie or show. The tracked file moves to `_review`, the chosen file goes where the app
  expects it (the tracked file's folder; for a TV episode with nothing tracked, the show's Season
  folder), and Radarr/Sonarr rescans just that movie or show. The app then asks it what it tracks and
  reports **[VERIFIED]** when it lists the new file and no longer the old one, or `!!` with what's
  wrong. A stray folder must hold exactly one video (the rest of the folder is left where it is), and
  a TV file needs an episode number in its name (like S01E02). A "title only" match asks you to check
  it first. **FIND MATCH** (shown on strays with no match, or only a weak one) opens a search box
  pre-filled from the file name: edit it, press Enter, and pick which title in your library the file
  is (with its IMDb/TMDb/TVDb ids, whether the app already tracks a file, and where it lives). You then
  confirm and the swap runs as above. Titles the app knows but your library lacks are listed but can't
  be picked: add them in Radarr/Sonarr first. **UNDO LAST MOVE** puts both files back. Needs a scan made with this version.
- **Tracked-file warning** — if you tick a file Radarr/Sonarr still tracks, you're warned, because
  moving it may make them re-download it.

## Setup
Pick each app from its dropdown — a **media server** (Plex or Jellyfin) and a **movie/TV library
manager** (Radarr/Sonarr). An app's settings appear only once you select it; apps that aren't built
yet (Emby, Medusa/SickGear) show as **coming soon**.

- **Radarr / Sonarr** — enter the address and API key (Settings > General > Security in each app).
- **Whisparr (adult)** — connects exactly like Radarr/Sonarr: address and API key. It auto-detects your edition — V3 “Eros” (scenes) or V2 (studios) — so there's nothing to pick. Its tab is labelled **ADULT**, stays hidden until you connect it, and glows pink instead of green so it's unmistakable at a glance; the copy stays light and clean.
- **Lidarr (music)** — connects like the others: address and API key. It cross-checks your music library the same way (Lidarr tracks the real file for each track; extra audio files are flagged), finds byte-identical copies, and reads format/bitrate/length with GET DETAILS. Its tab is labelled **MUSIC**, stays hidden until connected, and glows indigo.
  **TEST CONNECTION** checks it and maps your folders. **GRAB KEY FROM SERVER** can read the key
  automatically if that server allows local access without a sign-in (with a warning about what
  that means).
- **Mylar3 (comics)** — connects with an address and API key (enable the API and generate a key in
  Mylar3 under **Configuration > Web Interface > API**; default port **8090**). Mylar3 is older than the
  *arr apps and speaks its own command-style API, so it's wired up separately, but it works the same way
  for you: the issue files Mylar3 tracks are the keepers, any other comic file (`.cbz`, `.cbr`, `.cb7`,
  `.cbt`, `.cba`, `.pdf`) in a series folder is flagged as a possible duplicate, and stray folders are
  listed too. Its tab is labelled **COMICS**, stays hidden until connected, and glows soft yellow.
- **Plex** — **SIGN IN WITH PLEX** uses Plex's own page (your password never reaches the app), or
  **PROBE FOR BACKDOOR** if Plex trusts your network. You can revoke access anytime in your Plex
  account's Authorized Devices.
- **Jellyfin** — enter the address (e.g. `http://localhost:8096`) and an **API key** created in
  Jellyfin's **Dashboard > API Keys**. **TEST CONNECTION** checks it and maps your library folders.
  (The same key works for Emby, which is coming soon.)
- **PROBE LOCAL NETWORK** (first run) — scans only your own network for Radarr, Sonarr, Whisparr, Lidarr, Mylar3, Plex, Jellyfin/Emby and Medusa/SickGear, and
  offers to fill them in. Same-server addresses are grouped and the faster one is marked.
- **Options** — grouped into sub-sections: **Appearance** (see below), **Video details** (read after a
  scan or during every scan), **FFprobe** (**GET FFMPEG** downloads the video-detail tool for you — no
  manual install),
  **Default move locations** (a per-app folder for moved Movies/TV files), **Bug reports**, and
  **Security** (key storage and an HTTP warning). Each Settings section (Radarr, Sonarr, Plex,
  Options) folds so you can collapse what you're not using.
- **Appearance — lock to one colour** — normally each tab has its own phosphor colour (green, pink,
  indigo, yellow) and the screen flips green/amber now and then. Tick **Lock the whole app to one
  colour** and pick a preset (green, amber, pink, indigo, yellow) or a **custom** colour from the
  picker or a hex value, then **APPLY** — every page uses just that colour, with no cycling or glitch
  flip. A custom colour applies live and asks you to keep it; if you don't confirm within 10 seconds it
  reverts on its own, so a hard-to-read colour can never lock you out.

## Bug reports
If something unexpected breaks, it's logged on **this computer only** — a banner says so and
**nothing is sent**. **REVIEW & REPORT** shows exactly what a report contains (API keys, network
addresses and your Windows username are removed; file/folder names are not). From there:
- **Report Bug to the Developer** — opens a prefilled GitHub issue; nothing leaves your computer until you press Submit there (or copy the report and send it yourself). Once reported, this button is disabled so the same bug can't be filed twice.
- **Check bug report** — appears after you've reported one, and looks up its status on GitHub (open or closed) without leaving the app. If the issue still isn't on GitHub five minutes later, Report is re-enabled so you can try again. Status checks work for public repositories only and use no token.
- **Remove bug report** — permanently deletes that error's log from this computer.
- **Dismiss** — stops the reminder banner but keeps the log.

## Troubleshooting
- **Movies/TV manager scan unavailable** — connect Radarr/Sonarr in Setup for the smart scan; you can still **SCAN FOLDER** on any folder without them.
- **"NOT CHECKED" items** — Radarr/Sonarr point at a folder the app can't reach; map that root
  folder in Setup, then scan again.
- **No preview / SIGNAL LOST thumbnail** — the file moved or was renamed; click it to trace it.
- **ffprobe not found** — open **Settings > Options** and click **GET FFMPEG**; it downloads the tool
  for you (one click, no winget). The video-details column is optional — duplicate-finding works
  without it.
- **App won't start / "port in use"** — another copy is running; close it, or it's logged as a
  start-up error.
- **"answered with error 400 ... Bad Request - Invalid Hostname"** (Radarr, Sonarr, Lidarr and the
  other \*arr apps) — the app's **Allowed Hosts** setting is refusing the address you typed. Newer
  versions of these apps ask you to fill in a host list. Open the app's **Settings > General** and
  either leave **Allowed Hosts** empty (allow all) or add the address you use here, for example
  `192.168.0.100, localhost` plus the server's name if you open it by name. Save, restart that app,
  then press **TEST CONNECTION** again. The API key and sign-in are not the problem when you see this
  page.
- **"SERVER WANTS A SIGN-IN" after GRAB KEY FROM SERVER** — newer \*arr apps always require a sign-in,
  so the key can't be read automatically. Copy the API key from the app's **Settings > General >
  Security** and paste it in instead. HackOn only uses the API key, never your username or password.

## Your data
Everything stays on your computer. Settings and results are local files; API keys and the Plex
sign-in live in your OS keychain. See INSTALL.md for exact locations.
