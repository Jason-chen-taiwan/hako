# Changelog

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
