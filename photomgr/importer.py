"""Import new media: a Google Takeout (zip file or folder of takeout-*.zip) or any folder of photos/videos.

New files are copied into the library's YYYY/YYYY-MM_place/ folders (library.materialize), so the
source (phone, SD card, Takeout zips) can be removed afterwards. Then thumbs/faces/web run on the new rows only.

Importing the library folder itself is a rescan: files already inside it are indexed where they are
(no copying, the user's own folder layout is kept), and files deleted from it outside the app are
dropped from the index. The server runs this scan on start, so the library can simply be the folder
someone already keeps their photos in.
"""
import io
import json
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from . import faces, ingest, library, places, thumbs, webvideo
from .db import LIB, connect

MEDIA = ingest.PHOTO | ingest.VIDEO | {'.heif', '.webp', '.m4v', '.3gp', '.avi'}
VIDEOS = ingest.VIDEO | {'.m4v', '.3gp', '.avi'}


def _dms(v, ref):
    d, m, s = (float(x) for x in v)
    x = d + m / 60 + s / 3600
    return -x if ref in ('S', 'W') else x


def photo_meta(data):
    """(taken_at, lat, lon) from EXIF; missing parts are None."""
    try:
        ex = Image.open(io.BytesIO(data)).getexif()
    except Exception:
        return raw_meta(data)
    sub, gps = ex.get_ifd(0x8769), ex.get_ifd(0x8825)
    ts = lat = lon = None
    dt = sub.get(36867) or ex.get(306)  # DateTimeOriginal, else DateTime
    if dt:
        try:
            d = datetime.strptime(str(dt).strip('\x00 ')[:19], '%Y:%m:%d %H:%M:%S')
            off = sub.get(36881)  # OffsetTimeOriginal, e.g. '+08:00'
            if off:
                d = datetime.fromisoformat(d.isoformat() + str(off).strip('\x00 '))
            ts = int(d.timestamp())  # naive = this PC's timezone, same as the camera in practice
        except ValueError:
            pass
    try:
        lat, lon = _dms(gps[2], gps[1]), _dms(gps[4], gps[3])
        if lat == 0 and lon == 0:
            lat = lon = None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        lat = lon = None
    return ts, lat, lon


def raw_meta(data):
    """(taken_at, lat, lon) from a TIFF-based RAW (DNG, CR2, NEF, ARW, ...) that Pillow cannot open."""
    import piexif
    try:
        ex = piexif.load(data)
    except Exception:
        return None, None, None
    ts = lat = lon = None
    dt = ex['Exif'].get(36867) or ex['0th'].get(306)
    try:
        ts = int(datetime.strptime(dt.decode()[:19], '%Y:%m:%d %H:%M:%S').timestamp())
    except (AttributeError, ValueError):
        pass
    g = ex['GPS']
    try:
        lat = _dms([a / b for a, b in g[2]], g[1].decode())
        lon = _dms([a / b for a, b in g[4]], g[3].decode())
    except (KeyError, TypeError, ValueError, ZeroDivisionError, AttributeError):
        lat = lon = None
    return ts, lat, lon


def iso6709(s):
    # '+24.8138+120.9675+052.000/' -> (24.8138, 120.9675)
    import re
    m = re.match(r'([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)', s or '')
    return (float(m[1]), float(m[2])) if m else (None, None)


def video_meta(path):
    try:
        out = subprocess.run(['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries',
                              'format_tags', str(path)], capture_output=True, check=True).stdout
        tags = {k.lower(): v for k, v in json.loads(out).get('format', {}).get('tags', {}).items()}
    except Exception:
        return None, None, None
    ts = None
    # Apple's creationdate is the capture moment with its offset; creation_time can be the export time
    when = tags.get('com.apple.quicktime.creationdate') or tags.get('creation_time')
    if when:
        try:
            t = datetime.fromisoformat(when.replace('Z', '+00:00'))
            if tags.get('encoder', '').startswith('DJI'):
                t = t.replace(tzinfo=None)  # DJI cameras write local clock time but mark it UTC
            ts = int(t.timestamp())
        except ValueError:
            pass
    lat, lon = iso6709(tags.get('com.apple.quicktime.location.iso6709') or tags.get('location'))
    return ts, lat, lon


def in_library(src):
    try:
        return LIB is not None and src.resolve().is_relative_to(LIB.resolve())
    except OSError:
        return False


def drop_missing(con, state):
    """Library files deleted outside the app (Explorer, another program) leave the index too."""
    from . import trash
    rows = con.execute("SELECT id, path FROM media WHERE zip='' AND excluded<2").fetchall()
    gone = [r['id'] for r in rows if not (LIB / r['path']).exists()]
    # A drive that is half-unplugged or a renamed top folder must not wipe the index.
    if not gone or len(gone) > max(20, len(rows) // 2):
        state['missing'] = len(gone)
        return
    marks = ','.join('?' * len(gone))
    # purge() takes companions along and deletes their files; a RAW or live video still on disk
    # was not deleted by the user, so it stays as a photo/video of its own.
    keep = [r['id'] for r in con.execute(f"SELECT id, path FROM media WHERE companion_of IN ({marks})", gone)
            if r['id'] not in gone and (LIB / r['path']).exists()]
    with con:
        con.execute(f"UPDATE media SET companion_of=NULL WHERE id IN ({','.join('?' * len(keep))})", keep)
        con.execute(f"UPDATE media SET excluded=1 WHERE id IN ({marks})", gone)
    state['removed'] = trash.purge(con, set(gone))


def import_folder(src, state):
    """Register every photo/video under src. Outside the library: read in place (zip='@file') and
    library.materialize copies them in. Inside the library: indexed where they are (zip='', relative path)."""
    inside = in_library(src)
    lib = LIB.resolve() if inside else None
    con = connect()
    if inside:
        drop_missing(con, state)
    files = sorted(p for p in src.rglob('*') if p.is_file() and p.suffix.lower() in MEDIA
                   and not (inside and p.resolve().relative_to(lib).parts[0] == '_index'))
    state.update(stage='讀取相片', total=len(files), done=0)
    if inside:
        # same place = same file; tombstones (deleted in the app) keep their path, so they stay out
        known_path = {r['path'] for r in con.execute("SELECT path FROM media WHERE zip=''")}
    else:
        # Duplicate = same filename + same byte size as something already in the library.
        # ponytail: name+size, not a content hash, so the library needn't be re-read; hash if false matches show up
        known = {(r['name'].lower(), r['size']) for r in con.execute('SELECT name, size FROM media')}
    rows, photo_at = [], {}
    for i, p in enumerate(files):
        state['done'] = i + 1
        size = p.stat().st_size
        if inside:
            path = p.resolve().relative_to(lib).as_posix()
            if path in known_path:
                continue
        else:
            path = str(p)
            if (p.name.lower(), size) in known:
                state['skipped'] += 1
                continue
            known.add((p.name.lower(), size))
        video = p.suffix.lower() in VIDEOS
        ts, lat, lon = video_meta(p) if video else photo_meta(p.read_bytes())
        ts = ts or ingest.filename_time(p.name) or int(p.stat().st_mtime)
        rows.append(dict(zip='' if inside else '@file', path=path, name=p.name, kind='video' if video else 'photo',
                         size=size, taken_at=ts, lat=lat, lon=lon, src=p))
        if not video and p.suffix.lower() not in ingest.RAW:
            photo_at[(p.parent, p.stem.lower())] = path
    with con:
        n0 = con.total_changes
        con.executemany('INSERT OR IGNORE INTO media(zip,path,name,kind,size,taken_at,lat,lon) '
                        'VALUES(:zip,:path,:name,:kind,:size,:taken_at,:lat,:lon)', rows)
        state['added'] += con.total_changes - n0
        # Same name in the same folder rides along with the photo: the iPhone live-photo video
        # (IMG_1234.HEIC + .MOV), or the camera RAW shot next to its JPEG (DSC_1.JPG + .NEF).
        con.executemany('UPDATE media SET companion_of=(SELECT id FROM media WHERE path=?) WHERE path=?',
                        [(photo_at[(r['src'].parent, r['src'].stem.lower())], r['path']) for r in rows
                         if (r['kind'] == 'video' or r['src'].suffix.lower() in ingest.RAW)
                         and (r['src'].parent, r['src'].stem.lower()) in photo_at])


def takeout_zips(src):
    if src.is_file() and src.suffix.lower() == '.zip':
        return [src]
    return sorted(src.glob('takeout-*.zip')) if src.is_dir() else []


def import_takeout(zips, state):
    state.update(stage='讀取 Takeout', total=len(zips), done=0)
    state['added'] += ingest.run(zips=zips)  # zips are read in place, never copied
    state['done'] = len(zips)


def is_takeout(zp):
    with zipfile.ZipFile(zp) as z:
        return any(n.startswith('Takeout/') for n in z.namelist())


def run(src, state):
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(f'找不到 {src}')
    zips = takeout_zips(src)
    if zips == [src] and not is_takeout(src):
        # a plain zip (e.g. a Google Drive folder download): unpack outside the library, import as a folder
        tmp = Path(tempfile.mkdtemp(prefix='photomgr-'))
        try:
            state['stage'] = '解壓縮'
            with zipfile.ZipFile(src) as z:
                z.extractall(tmp)  # zipfile drops absolute paths and '..'
            return run(tmp, state)  # the files are copied into the library before tmp goes
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    state.update(added=0, skipped=0)
    import_takeout(zips, state) if zips else import_folder(src, state)
    steps = [('辨識地點', places.run), ('複製到相簿資料夾', lambda: library.materialize(state)),
             ('產生縮圖', thumbs.run), ('辨識人臉', faces.run), ('轉換影片', webvideo.run),
             ('更新瀏覽頁', library.write_viewer)]
    for stage, step in steps:
        if step is library.write_viewer and not (state['added'] or state.get('removed')):
            continue  # nothing changed; rebuilding the read-only page is slow on big libraries
        state['stage'] = stage
        step()
    state['stage'] = '完成'
