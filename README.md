<p align="center"><img src="docs/logo.svg" width="120" alt="Hako logo"></p>

# Hako 箱

**A photo library that lives in one folder and goes wherever you copy it.**

Hako turns a Google Takeout export, a phone's DCIM folder, or any pile of photos and videos into a
self-contained library. You can browse it by **time**, **people** (local face recognition) and
**places** (offline map). Everything runs on your own computer, and your photos are never uploaded.

[繁體中文說明](README.zh-TW.md) · [操作手冊 (User manual, zh-TW)](docs/MANUAL.zh-TW.md)

![Timeline](docs/screenshots/timeline.png)

| Places map | Viewer with details |
|---|---|
| ![Map](docs/screenshots/map.png) | ![Viewer](docs/screenshots/viewer.png) |

<sub>Screenshots use generated demo images, not real photos.</sub>

## Features

- **Import.** Accepts Google Takeout zips (one zip, or a folder of `takeout-*.zip`) and any folder of
  photos and videos. Hako skips items it has already imported. It pairs Live Photos with their video
  clip and reads dates and GPS from EXIF and QuickTime metadata. Items in the Takeout trash are
  skipped. So is the Takeout locked folder, unless you ask for it.
- **Timeline.** Photos are grouped by day. You can select several at once by ticking a whole day or
  by Shift-clicking a range.
- **People.** Faces are found and grouped on your machine with OpenCV (YuNet and SFace). You can
  name people, merge them, hide them, and remove wrong faces. Faces in later imports join the
  people you already have.
- **Places.** Place names come from offline reverse geocoding. The map shows photos as clusters
  and as a heatmap.
- **Albums, favourites and archive**, plus search by person, place, file name or caption.
- **Video.** Most browsers cannot play HEVC, the format newer iPhones record in. Hako makes an H.264
  copy of each HEVC video and plays that instead. It uses NVIDIA NVENC when the GPU has it. iPhone
  slow-motion clips play slowed down, as they do on the phone.
- **Trash.** Deleted items go to the trash first. From there you can restore them, delete them
  permanently, or empty the whole trash.
- **Export.**
  - **Full export** copies the whole library.
  - **Selective export** copies only what you choose: the current selection, an album, a person, a
    date range, or a place.
  - Either way the result is a complete library of its own, with its own launcher and a read-only
    HTML page that opens without any server.
- **Use the folder you already have.** Point Hako at the folder where your photos already live.
  It indexes them where they are, without copying, moving or renaming anything. Files you add to
  or delete from that folder later are picked up the next time Hako starts.
- **Portable.** All paths are stored relative to the library folder. Copy the folder to another drive
  or computer, double-click `開啟相簿.bat`, and it works.

Hako is not affiliated with Google. It only reads the files Google Takeout gives you.

## Is it a static or a dynamic site?

Both:

| | What it is | Needs |
|---|---|---|
| **Manager** (`開啟相簿.bat`, `http://127.0.0.1:8000`) | Dynamic. A local FastAPI server, so you can import, edit, delete and export. | Python, ffmpeg |
| **Read-only page** (`相簿(唯讀瀏覽).html`) | Static. One HTML file that reads `_index/data.js` and opens straight from disk (`file://`). | Only a browser |

The server only listens on `127.0.0.1`, so other devices on your network cannot reach it.

## Quick start (Windows)

1. Install **Python 3.12+**: <https://www.python.org/downloads/>. Tick "Add python.exe to PATH" during setup.
2. Install **ffmpeg**: `winget install Gyan.FFmpeg`, then open a new terminal.
3. Get the code and install the dependencies:
   ```bat
   git clone https://github.com/Jason-chen-taiwan/hako.git
   cd hako
   python -m pip install -r requirements.txt
   ```
4. Double-click `open-photos.bat`. On the first run it asks where your library should live
   (for example `D:\Photos`). After that the browser opens at <http://127.0.0.1:8000>.
5. In the sidebar, use **匯入相片 (Import)**. Paste the path of a Takeout zip, a folder of zips, or a
   photo folder, then wait for it to finish. Faces, places and video copies are processed in the
   same run.

**Already keep your photos in a folder?** At step 4, give that folder (for example
`D:\My Pictures`) as the library. Hako indexes everything inside it in place and adds only an
`_index` folder, a launcher and the read-only page. Nothing is copied, moved or renamed. To add more
photos later, drop them anywhere in that folder. They show up the next time Hako starts, or when you
press **重新掃描相簿資料夾 (Rescan)**.

The same steps from a terminal:

```bat
python -m photomgr --lib D:\Photos import "C:\Downloads\takeout-20260101T000000Z-001.zip"
python -m photomgr serve
```

## The library folder

```
D:\Photos\
├─ 2024\
│  └─ 2024-05_臺中\IMG_0734.HEIC  ← your original files, never re-encoded
├─ 開啟相簿.bat                    ← opens the manager (installs Python packages if missing)
├─ 相簿(唯讀瀏覽).html             ← read-only page, no server needed
└─ _index\
   ├─ photos.db                    ← SQLite: dates, places, faces, albums, trash
   ├─ thumbs\  faces\  web\         ← thumbnails, face crops, H.264 copies of HEVC videos
   ├─ models\                       ← face models, downloaded on first use
   ├─ data.js                       ← data for the read-only page
   └─ app\                          ← a copy of Hako itself, so the folder runs on its own
```

To move the library, copy the whole folder. On the new computer, install Python and ffmpeg, then
double-click `開啟相簿.bat`.

## Command line

```
python -m photomgr [--lib <library folder>] <command>

serve [library]     open the manager; remembers the last library in ~/.photomgr-library
import <source>     add a Takeout zip, a folder of Takeout zips, or any photo folder
export <target>     copy the whole library to <target> as a new library
places|thumbs|faces|web   run a single processing step again
```

Selective export is in the web UI: the export button on a selection, an album, a person page, or
the sidebar export box.

## Privacy and network use

Your photos stay on your computer. Hako connects to the network only for these:

- `pip install`: Python packages, from PyPI.
- The first face scan downloads two ONNX models from the
  [OpenCV model zoo](https://github.com/opencv/opencv_zoo) on GitHub.
- The web UI loads Leaflet from unpkg.com, and map tiles from openstreetmap.org.

The manager has no login. It is meant for one person on one computer, so do not expose port 8000
to a network.

## Requirements and platform

- Windows 10 or 11 is tested. The Python code is cross-platform, but the `.bat` launchers are
  Windows-only. On macOS or Linux, install ffmpeg with `brew install ffmpeg` or
  `sudo apt install ffmpeg`, then run:
  ```sh
  python3 -m photomgr --lib ~/Pictures serve
  # or open a copied library with its own bundled app:
  PYTHONPATH=/path/to/library/_index/app python3 -m photomgr serve /path/to/library
  ```
- Supported files: `.jpg .jpeg .png .heic .heif .gif .webp` photos, camera RAW
  (`.dng .cr2 .cr3 .nef .arw .orf .rw2 .raf .pef .srw`) and `.mp4 .mov .m4v .3gp .avi` videos.
  A RAW file next to a JPEG of the same name (`DSC_0001.JPG` + `DSC_0001.NEF`) is kept with that
  photo instead of showing twice. You can download it from the viewer's ⋮ menu.
- Python 3.12+, and ffmpeg/ffprobe on `PATH`.
- Optional: an NVIDIA GPU for faster video conversion.

## Development

```bat
python -m pip install -r requirements.txt
python -m pytest -q
```

The code is in `photomgr/`:

| File | Does |
|---|---|
| `importer.py`, `ingest.py` | Import Takeout zips and folders |
| `library.py` | Library layout, copying files in, export, launcher |
| `places.py` | Offline reverse geocoding |
| `thumbs.py` | Thumbnails |
| `faces.py` | Face detection and clustering |
| `webvideo.py` | HEVC to H.264 copies, slow-motion detection |
| `trash.py` | Permanent delete |
| `app.py` | The local API |
| `ui/index.html` | The single-file web UI |

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Known limitations

- Slow motion is slowed for the middle 70% of each clip. The slow section you set on the phone is
  kept in the phone's Photos app, not in the file, so Hako cannot read it.
- For very large libraries, refreshing the read-only page takes a minute or two after changes.
- There are no user accounts or sharing. Hako is single-user and local by design.

## Credits

Hako is built on [FastAPI](https://fastapi.tiangolo.com/), [OpenCV](https://opencv.org/) with the
YuNet and SFace models from the [OpenCV zoo](https://github.com/opencv/opencv_zoo),
[scikit-learn](https://scikit-learn.org/), [Pillow](https://python-pillow.org/) and
[pillow-heif](https://github.com/bigcat88/pillow_heif),
[reverse_geocoder](https://github.com/thampiman/reverse-geocoder) with
[GeoNames](https://www.geonames.org/) data, [Leaflet](https://leafletjs.com/),
[OpenStreetMap](https://www.openstreetmap.org/copyright) and [FFmpeg](https://ffmpeg.org/).
Each one is under its own license.

## License

[MIT](LICENSE)
