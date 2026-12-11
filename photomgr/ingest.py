import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .db import all_zips, connect, zip_path

SKIP = {'垃圾桶', '失敗的影片'}
LOCKED = '已上鎖的資料夾'
RAW = {'.dng', '.cr2', '.cr3', '.nef', '.arw', '.orf', '.rw2', '.raf', '.pef', '.srw'}  # camera RAW
PHOTO = {'.jpg', '.jpeg', '.png', '.heic', '.gif'} | RAW
VIDEO = {'.mp4', '.mov'}
EDITED = '-已編輯'


def sidecar_name(path):
    m = re.match(r'(.*?)(\(\d+\))?(\.[^./]+)$', path)
    return f'{m[1]}{m[3]}.supplemental-metadata{m[2] or ""}.json'


def filename_time(name):
    m = re.search(r'((?:19|20)\d\d)[-_]?(\d\d)[-_]?(\d\d)', name)
    if not m:
        return None
    try:
        return int(datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def parse_sidecar(d):
    ts = int(d['photoTakenTime']['timestamp']) if 'photoTakenTime' in d else None
    g = d.get('geoData') or {}
    lat, lon = g.get('latitude') or 0.0, g.get('longitude') or 0.0
    if lat == 0.0 and lon == 0.0:
        lat = lon = None
    return ts, lat, lon


def plan_rows(names, read_json, include_locked=False):
    media = {}
    for p, (zp, size) in names.items():
        parts = p.split('/')
        ext = Path(p).suffix.lower()
        if len(parts) < 4 or ext not in PHOTO | VIDEO:
            continue
        if parts[2] in SKIP or (parts[2] == LOCKED and not include_locked):
            continue
        media[p] = dict(zip=zp, path=p, name=parts[-1], size=size,
                        kind='photo' if ext in PHOTO else 'video',
                        taken_at=None, lat=None, lon=None, companion=None)

    sidecar_of = {}
    for p in list(media):
        stem, ext = p.rsplit('.', 1)
        if stem.endswith(EDITED):
            orig = stem[:-len(EDITED)] + '.' + ext
            media.pop(orig, None)  # keep the edited version only
            sidecar_of[p] = sidecar_name(orig)
        else:
            sidecar_of[p] = sidecar_name(p)

    photo_by_stem = {p.rsplit('.', 1)[0].lower(): p for p, r in media.items() if r['kind'] == 'photo'}
    for p, r in media.items():
        side = sidecar_of[p]
        if side not in names and r['kind'] == 'video':
            comp = photo_by_stem.get(p.rsplit('.', 1)[0].lower())
            if comp:
                r['companion'] = comp
                side = sidecar_of[comp]
        if side in names:
            r['taken_at'], r['lat'], r['lon'] = parse_sidecar(read_json(side))
        if r['taken_at'] is None:
            r['taken_at'] = filename_time(r['name'])
    return list(media.values())


def run(include_locked=False, zips=None):
    """zips=None: every takeout-*.zip in the known folders (stored by name); else the given zips (stored by full path)."""
    given = zips is not None
    names = {}
    for zp in (zips if given else all_zips()):
        with zipfile.ZipFile(zp) as z:
            for i in z.infolist():
                if not i.is_dir():
                    names[i.filename] = (str(zp) if given else zp.name, i.file_size)
    opened = {}

    def read_json(p):
        zn = names[p][0]
        z = opened.get(zn) or opened.setdefault(zn, zipfile.ZipFile(zn if given else zip_path(zn)))
        return json.loads(z.read(p))

    rows = plan_rows(names, read_json, include_locked)
    con = connect()
    # already imported (path) or already moved into a library (origin): skip, also for deleted tombstones
    seen = {r[0] for r in con.execute('SELECT path FROM media UNION SELECT origin FROM media WHERE origin IS NOT NULL')}
    rows = [r for r in rows if r['path'] not in seen]
    with con:
        con.executemany(
            'INSERT OR IGNORE INTO media(zip,path,name,kind,size,taken_at,lat,lon) '
            'VALUES(:zip,:path,:name,:kind,:size,:taken_at,:lat,:lon)', rows)
        con.executemany(
            'UPDATE media SET companion_of=(SELECT id FROM media WHERE path=?1 OR origin=?1) WHERE path=?2',
            [(r['companion'], r['path']) for r in rows if r['companion']])
    n = con.execute('SELECT kind, COUNT(*) c FROM media GROUP BY kind').fetchall()
    print('ingest:', {r['kind']: r['c'] for r in n})
    return len(rows)
