import os
import sqlite3
import threading
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # code folder (also where old Takeout zips may sit)
# A library is a self-contained folder: photos in YYYY/YYYY-MM_place/, everything else in _index/.
# Without one (first-time Takeout setup), work data lives in ROOT/data as before.
LIB = Path(os.environ['PHOTOMGR_LIBRARY']) if os.environ.get('PHOTOMGR_LIBRARY') else None
DATA = LIB / '_index' if LIB else ROOT / 'data'

SCHEMA = """
CREATE TABLE IF NOT EXISTS media(
  id INTEGER PRIMARY KEY,
  zip TEXT NOT NULL, path TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  kind TEXT NOT NULL, taken_at INTEGER, lat REAL, lon REAL, place TEXT,
  companion_of INTEGER REFERENCES media(id), size INTEGER NOT NULL,
  thumb INTEGER NOT NULL DEFAULT 0, faces_done INTEGER NOT NULL DEFAULT 0,
  excluded INTEGER NOT NULL DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS person(
  id INTEGER PRIMARY KEY, name TEXT, hidden INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS face(
  id INTEGER PRIMARY KEY, media_id INTEGER NOT NULL REFERENCES media(id),
  x INTEGER, y INTEGER, w INTEGER, h INTEGER, emb BLOB NOT NULL,
  person_id INTEGER REFERENCES person(id));
CREATE TABLE IF NOT EXISTS album(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS album_item(
  album_id INTEGER NOT NULL REFERENCES album(id) ON DELETE CASCADE,
  media_id INTEGER NOT NULL REFERENCES media(id), PRIMARY KEY(album_id, media_id));
"""
# columns added after the first release; ALTERed into existing DBs by connect()
MEDIA_EXTRA = {'fav': 'INTEGER NOT NULL DEFAULT 0', 'archived': 'INTEGER NOT NULL DEFAULT 0', 'caption': 'TEXT',
              'web': 'INTEGER NOT NULL DEFAULT 0',
              'slow': 'REAL',
              'aspect': 'REAL',  # thumbnail width/height, saved so the page loads without opening thumbs  # slow-motion playback rate; NULL = not checked, 0 = normal speed
              'origin': 'TEXT'}  # Takeout path a library file came from; stops re-imports


def connect(path=None):
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path or DATA / 'photos.db', timeout=30)
    con.execute("PRAGMA journal_mode=WAL")  # readers (web UI) never block the faces/thumbs writers
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute('PRAGMA table_info(media)')}
    for col, decl in MEDIA_EXTRA.items():
        if col not in have:
            con.execute(f'ALTER TABLE media ADD COLUMN {col} {decl}')
    con.execute('PRAGMA foreign_keys=ON')
    return con


_zips, _lock = {}, threading.Lock()


def zip_dirs():
    # Takeout zips may live beside the code or on another drive: data/zip_dirs.txt lists extra folders
    extra = DATA / 'zip_dirs.txt'
    return [ROOT] + ([Path(l.strip()) for l in extra.read_text(encoding='utf-8').splitlines() if l.strip()]
                     if extra.exists() else [])


def all_zips():
    found = {}
    for d in zip_dirs():
        for z in sorted(d.glob('takeout-*.zip')) if d.exists() else []:
            found.setdefault(z.name, z)
    return [found[n] for n in sorted(found)]


def zip_path(name):
    dirs = zip_dirs()
    for d in dirs:
        if (d / name).exists():
            return d / name
    raise FileNotFoundError(f'找不到 {name}（找過：{", ".join(map(str, dirs))}）')


def read_member(zip_name, path):
    # zip '' = file inside the library, '@file' = file in an import source folder, else a Takeout zip
    if not zip_name:
        return ((LIB or DATA) / path).read_bytes()
    if zip_name == '@file':
        return Path(path).read_bytes()
    # ponytail: one global lock around zip reads; per-zip locks if serving gets slow
    with _lock:
        z = _zips.get(zip_name) or _zips.setdefault(zip_name, zipfile.ZipFile(zip_name if Path(zip_name).is_absolute() else zip_path(zip_name)))
        return z.read(path)


def log_error(con, media_id, exc):
    con.execute('UPDATE media SET error=? WHERE id=?', (repr(exc), media_id))
    with open(DATA / 'errors.log', 'a', encoding='utf-8') as f:
        f.write(f'{media_id}\t{exc!r}\n')
