"""A library is one self-contained, portable folder:

    <library>/YYYY/YYYY-MM_place/IMG_0001.JPG   the photos and videos themselves (plain files)
    <library>/_index/photos.db                   people, albums, places, favourites, trash ...
    <library>/_index/thumbs|faces|web|models     generated data
    <library>/_index/app/                         a copy of this program
    <library>/開啟相簿.bat                         double-click: full manager in the browser
    <library>/相簿(唯讀瀏覽).html                  read-only browsing, no Python needed

All paths stored in photos.db are relative to the library, so the folder can be moved to any
drive or computer and opened from there.
"""
import json
import shutil
import sqlite3
from pathlib import Path

from .db import DATA, LIB, ROOT, connect, read_member
from .export import UI, build_data, local_month, month_folders, person_names, safe, tag

LAUNCHER = '開啟相簿.bat'
VIEWER = '相簿(唯讀瀏覽).html'
GENERATED = ('thumbs', 'faces', 'web', 'models')
BAT = r'''@echo off
rem Opens this photo library in the browser. Keep this window open while using it.
cd /d "%~dp0"
set "PYTHONPATH=%~dp0_index\app"
python --version >nul 2>&1 || (echo Python 3 is required: https://www.python.org/downloads/ & pause & exit /b)
python -c "import fastapi, uvicorn, cv2, sklearn, reverse_geocoder, pillow_heif, piexif, rawpy" >nul 2>&1 || python -m pip install -r "_index\app\requirements.txt"
start "" /min cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000/"
python -m photomgr serve "%~dp0."
pause
'''


def month_dirs(lib):
    """{(year, month): 'YYYY/YYYY-MM_place'} for month folders that already exist."""
    out = {}
    for d in lib.glob('[12][0-9][0-9][0-9]/[12][0-9][0-9][0-9]-[01][0-9]*'):
        if d.is_dir():
            out.setdefault((int(d.name[:4]), int(d.name[5:7])), d.relative_to(lib).as_posix())
    return out


def materialize(state=None):
    """Copy media that still live in a Takeout zip or an import folder into the library folders."""
    if not LIB:
        raise ValueError('還沒有相簿資料夾：用 --lib <資料夾> 或 serve <資料夾> 開啟')
    con = connect()
    # photos first, so a live-photo clip can follow its photo into the same folder
    rows = con.execute("SELECT * FROM media WHERE zip<>'' AND excluded<2 "
                       "ORDER BY companion_of IS NOT NULL, id").fetchall()
    if not rows:
        return 0
    have = month_dirs(LIB)  # existing month folders keep their names; files never move
    new = month_folders([r for r in rows if r['taken_at'] is not None and local_month(r['taken_at']) not in have])
    used = {p.lower() for (p,) in con.execute("SELECT path FROM media WHERE zip=''")}
    if state is not None:
        state.update(total=len(rows), done=0)
    for i, r in enumerate(rows, 1):
        parent = r['companion_of'] and con.execute("SELECT path FROM media WHERE id=? AND zip=''",
                                                   (r['companion_of'],)).fetchone()
        m = local_month(r['taken_at']) if r['taken_at'] is not None else None
        if parent:
            folder = parent[0].rpartition('/')[0]
        elif m is None:
            folder = '未知時間'
        else:
            folder = have.get(m) or new[m]
        rel = f"{folder}/{safe(r['name'])}"
        if rel.lower() in used or (LIB / rel).exists():
            stem, _, ext = rel.rpartition('.')
            rel = f"{stem}_{r['id']}.{ext}"
        dest = LIB / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + '.part')
        part.write_bytes(read_member(r['zip'], r['path']))
        part.replace(dest)
        used.add(rel.lower())
        con.execute("UPDATE media SET origin=?, zip='', path=? WHERE id=?",
                    (None if r['zip'] == '@file' else r['path'], rel, r['id']))
        if i % 100 == 0:
            con.commit()
        if state is not None:
            state['done'] = i
    con.commit()
    return len(rows)


def write_viewer(con=None, lib=None, data=None):
    """(Re)write the read-only page and its data for a library."""
    con, lib, data = con or connect(), lib or LIB, data or DATA
    payload = build_data(con, False)
    (data / 'data.js').write_text('window.DATA=' + json.dumps(payload, ensure_ascii=False) + ';', encoding='utf-8')
    html = UI.read_text(encoding='utf-8').replace('src="data.js"', 'src="_index/data.js"')
    (lib / VIEWER).write_text(html, encoding='utf-8')


def install_app(lib):
    """Put a runnable copy of this program inside the library."""
    app = lib / '_index' / 'app'
    shutil.copytree(ROOT / 'photomgr', app / 'photomgr', dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copyfile(ROOT / 'requirements.txt', app / 'requirements.txt')
    (lib / LAUNCHER).write_text(BAT.replace('\n', '\r\n'), encoding='ascii')


def _copy(src, dst):
    if src.exists() and not (dst.exists() and dst.stat().st_size == src.stat().st_size):
        dst.parent.mkdir(parents=True, exist_ok=True)
        part = dst.with_name(dst.name + '.part')
        shutil.copyfile(src, part)
        part.replace(dst)


def export_library(target, ids=None, state=None):
    """Copy the library (ids=None: everything) or just `ids` into `target` as a new library.
    Re-exporting to the same target only copies what changed."""
    state = {} if state is None else state
    target = Path(target)
    if not LIB:
        raise ValueError('還沒有相簿資料夾：用 --lib <資料夾> 或 serve <資料夾> 開啟')
    if target.resolve() == LIB.resolve() or LIB.resolve() in target.resolve().parents:
        raise ValueError('不能匯出到目前的相簿資料夾裡面')
    target.mkdir(parents=True, exist_ok=True)
    old_db = target / '_index' / 'photos.db'
    if any(target.iterdir()) and not old_db.exists():
        raise ValueError(f'{target} 不是空資料夾，也不是之前匯出的相簿；請選空資料夾')
    materialize()  # anything still in a zip or import folder must be in the library first
    con = connect()
    if ids is None:
        keep = {r[0] for r in con.execute('SELECT id FROM media')}
    else:
        ids = {int(i) for i in ids}
        keep = {r[0] for r in con.execute('SELECT id, companion_of FROM media WHERE excluded=0')
                if r[0] in ids or r[1] in ids}
    rows = [r for r in con.execute('SELECT * FROM media WHERE excluded<2') if r['id'] in keep]

    idx = target / '_index'
    idx.mkdir(exist_ok=True)
    names = person_names(con)
    state.update(done=0, total=len(rows))
    for r in rows:
        dst = target / r['path']
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            part = dst.with_name(dst.name + '.part')
            shutil.copyfile(LIB / r['path'], part)
            tag(part, dst, names.get(r['id']))  # people's names into the copy's keywords
            part.replace(dst)
        _copy(DATA / 'thumbs' / f"{r['id']}.jpg", idx / 'thumbs' / f"{r['id']}.jpg")
        _copy(DATA / 'web' / f"{r['id']}.mp4", idx / 'web' / f"{r['id']}.mp4")
        state['done'] += 1

    # database: full copy, then drop whatever is not exported
    part = idx / 'photos.db.part'
    part.unlink(missing_ok=True)
    raw = sqlite3.connect(part)
    con.backup(raw)
    raw.close()
    dst = connect(part)
    if ids is not None:
        drop = [(i,) for (i,) in dst.execute('SELECT id FROM media') if i not in keep]
        with dst:
            dst.executemany('DELETE FROM face WHERE media_id=?', drop)
            dst.executemany('DELETE FROM album_item WHERE media_id=?', drop)
            dst.executemany('UPDATE media SET companion_of=NULL WHERE companion_of=?', drop)
            dst.executemany('DELETE FROM media WHERE id=?', drop)
            dst.execute('DELETE FROM person WHERE id NOT IN (SELECT person_id FROM face WHERE person_id IS NOT NULL)')
            dst.execute('DELETE FROM album WHERE id NOT IN (SELECT album_id FROM album_item)')
    for (fid,) in dst.execute('SELECT id FROM face'):
        _copy(DATA / 'faces' / f'{fid}.jpg', idx / 'faces' / f'{fid}.jpg')
    for f in (DATA / 'models').glob('*') if (DATA / 'models').exists() else []:
        _copy(f, idx / 'models' / f.name)
    # files from an earlier export to this target that are no longer part of it
    if old_db.exists():
        now = {p for (p,) in dst.execute("SELECT path FROM media WHERE excluded<2")}
        old = sqlite3.connect(old_db)
        for (p,) in old.execute("SELECT path FROM media WHERE zip=''"):
            if p not in now:
                (target / p).unlink(missing_ok=True)
        old.close()
    write_viewer(dst, target, idx)
    dst.execute('PRAGMA journal_mode=DELETE')  # one plain file on the drive, no -wal/-shm beside it
    dst.close()
    part.replace(old_db)
    for suffix in ('-wal', '-shm'):
        Path(str(part) + suffix).unlink(missing_ok=True)
    install_app(target)
    return len(rows)


def adopt(lib, rows):
    """Match already-copied files (from the old export) to rows by month folder + file name."""
    disk = {}
    for p in list(lib.glob('[12][0-9][0-9][0-9]/*/*')) + list(lib.glob('未知時間/*')):
        month = '未知時間' if p.parent.name == '未知時間' else p.parent.name[:7]
        disk.setdefault((month, p.name.lower()), p.relative_to(lib).as_posix())
    found, claimed = {}, set()
    for r in sorted(rows, key=lambda r: r['id']):
        if r['taken_at'] is None:
            month = '未知時間'
        else:
            y, m = local_month(r['taken_at'])
            month = f'{y}-{m:02d}'
        stem, _, ext = safe(r['name']).rpartition('.')
        for name in (safe(r['name']), f"{stem}_{r['id']}.{ext}"):
            rel = disk.get((month, name.lower()))
            if rel and rel not in claimed:
                found[r['id']] = rel
                claimed.add(rel)
                break
    return found


def migrate(old_data):
    """One-time: turn the old work folder (ROOT/data + Takeout zips) and an export already copied
    into LIB into a library. Files already in LIB are adopted, the rest is copied from the zips."""
    old_data = Path(old_data)
    DATA.mkdir(parents=True, exist_ok=True)
    if (DATA / 'photos.db').exists() and connect().execute("SELECT COUNT(*) FROM media WHERE zip=''").fetchone()[0]:
        raise ValueError(f'{LIB} 已經是相簿了')
    src, dst = sqlite3.connect(old_data / 'photos.db'), sqlite3.connect(DATA / 'photos.db')
    src.backup(dst)
    src.close()
    dst.close()
    for f in ('zip_dirs.txt',):
        if (old_data / f).exists():
            shutil.copyfile(old_data / f, DATA / f)
    for sub in GENERATED:
        if (old_data / sub).exists():
            for f in (old_data / sub).iterdir():
                _copy(f, DATA / sub / f.name)
    con = connect()
    rows = con.execute("SELECT * FROM media WHERE zip<>''").fetchall()
    found = adopt(LIB, rows)
    with con:
        con.executemany("UPDATE media SET origin=path, zip='', path=? WHERE id=?", [(p, i) for i, p in found.items()])
    print('migrate: adopted', len(found), 'of', len(rows))
    print('migrate: copied from zips', materialize())
    write_viewer(con)
    install_app(LIB)

