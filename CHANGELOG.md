# Changelog

## 0.3.0 — 2026-12-12

- Camera RAW support (DNG, CR2, CR3, NEF, ARW, ORF, RW2, RAF, PEF, SRW). Thumbnails, faces and the
  viewer use the embedded preview. Dates and GPS come from the RAW's EXIF.
- A RAW next to a JPEG of the same name stays with that photo and can be downloaded from the viewer.
- HEIF images now show in the viewer, not only HEIC.
- Rescan: when a photo is deleted outside the app, its RAW or live-photo video that is still on
  disk is kept as an item of its own, instead of being deleted with it.

## 0.2.0 — 2026-12-12

- Use an existing photo folder as the library: files are indexed where they are, never copied or moved.
- The library folder is rescanned on start (and from a Rescan button): added files appear, files
  deleted outside the app leave the index. A rescan that finds more than half the files missing
  changes nothing, in case a drive is not connected.
- Logo.

## 0.1.0 — 2026-12-11

First public release.

- Import Google Takeout zips, folders of Takeout zips, and any photo folder, without duplicates.
- A portable library folder: originals sorted into `YYYY/YYYY-MM_place/`, with the index, the app
  and the launcher stored inside it.
- Timeline, people (local face recognition), places (offline geocoding and map), albums,
  favourites, archive, search.
- H.264 copies of HEVC videos for browser playback; iPhone slow-motion playback.
- Trash with restore, permanent delete and empty.
- Full and selective export (selection, album, person, date range, place) into a new library.
- A read-only HTML page that opens without a server.
