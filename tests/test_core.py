from photomgr.ingest import sidecar_name, plan_rows

Y = 'Takeout/Google 相簿/2024 年的相片/'


def test_sidecar_name():
    assert sidecar_name(Y + 'IMG_1.JPG') == Y + 'IMG_1.JPG.supplemental-metadata.json'
    assert sidecar_name(Y + 'IMG_1(1).JPG') == Y + 'IMG_1.JPG.supplemental-metadata(1).json'


def test_plan_rows():
    meta = {'photoTakenTime': {'timestamp': '1715774400'},
            'geoData': {'latitude': 24.1, 'longitude': 120.6}}
    nogeo = {'photoTakenTime': {'timestamp': '1715774400'},
             'geoData': {'latitude': 0.0, 'longitude': 0.0}}
    files = {
        Y + 'IMG_1.HEIC': meta, Y + 'IMG_1.MP4': None,           # live photo
        Y + 'a.png': nogeo, Y + 'a-已編輯.png': None,             # edited copy
        Y + 'IMG_20230102_1.jpg': None,                           # filename date
        'Takeout/Google 相簿/垃圾桶/x.jpg': meta,                  # skipped
        'Takeout/Google 相簿/已上鎖的資料夾/y.jpg': meta,           # skipped by default
    }
    names, jsons = {}, {}
    for p, m in files.items():
        names[p] = ('z1.zip', 100)
        if m:
            names[sidecar_name(p)] = ('z2.zip', 10)
            jsons[sidecar_name(p)] = m
    rows = {r['path']: r for r in plan_rows(names, jsons.__getitem__)}
    assert set(rows) == {Y + 'IMG_1.HEIC', Y + 'IMG_1.MP4', Y + 'a-已編輯.png', Y + 'IMG_20230102_1.jpg'}
    h = rows[Y + 'IMG_1.HEIC']
    assert (h['kind'], h['taken_at'], h['lat'], h['lon']) == ('photo', 1715774400, 24.1, 120.6)
    v = rows[Y + 'IMG_1.MP4']
    assert (v['kind'], v['taken_at'], v['companion']) == ('video', 1715774400, Y + 'IMG_1.HEIC')
    e = rows[Y + 'a-已編輯.png']
    assert (e['taken_at'], e['lat']) == (1715774400, None)
    assert rows[Y + 'IMG_20230102_1.jpg']['taken_at'] == 1672617600
    locked = plan_rows(names, jsons.__getitem__, include_locked=True)
    assert any('已上鎖' in r['path'] for r in locked)


def test_place_name():
    from photomgr.places import place_name
    assert place_name({'name': 'Taichung', 'admin1': 'Taiwan', 'cc': 'TW'}) == '臺中, 台灣, TW'
    assert place_name({'name': 'Nowhere', 'admin1': 'X', 'cc': 'US'}) == 'Nowhere, X, US'


def test_make_thumb(tmp_path):
    import io
    from PIL import Image
    from photomgr.thumbs import make_thumb
    buf = io.BytesIO()
    Image.new('RGB', (2000, 1000), 'red').save(buf, 'JPEG')
    out = tmp_path / '1.jpg'
    make_thumb(buf.getvalue(), 'photo', out)
    assert Image.open(out).size == (400, 200)


def test_cluster():
    import numpy as np
    from photomgr.faces import cluster
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=128), rng.normal(size=128)
    pts = [a + rng.normal(scale=.05, size=128) for _ in range(4)] + \
          [b + rng.normal(scale=.05, size=128) for _ in range(4)] + [rng.normal(size=128)]
    e = np.array(pts)
    e /= np.linalg.norm(e, axis=1, keepdims=True)
    lab = cluster(e)
    assert len(set(lab[:4])) == 1 and len(set(lab[4:8])) == 1
    assert lab[0] != lab[4] and lab[0] != -1 and lab[8] == -1


def test_photo_meta_reads_exif_time_and_gps():
    import io
    from PIL import Image
    from photomgr.importer import photo_meta
    im = Image.new('RGB', (8, 8))
    ex = Image.Exif()
    ex.get_ifd(0x8769).update({36867: '2024:05:01 10:20:30', 36881: '+08:00'})
    ex.get_ifd(0x8825).update({1: 'N', 2: (24.0, 48.0, 0.0), 3: 'E', 4: (120.0, 58.0, 12.0)})
    buf = io.BytesIO(); im.save(buf, 'JPEG', exif=ex)
    ts, lat, lon = photo_meta(buf.getvalue())
    assert ts == 1714530030  # 2024-05-01 02:20:30 UTC
    assert abs(lat - 24.8) < 1e-6 and abs(lon - 120.97) < 1e-3


def test_iso6709():
    from photomgr.importer import iso6709
    assert iso6709('+24.8138+120.9675+052.000/') == (24.8138, 120.9675)
    assert iso6709(None) == (None, None)


def test_match_known_assigns_new_face_to_closest_person(tmp_path):
    import numpy as np
    from photomgr.db import connect
    from photomgr.faces import match_known
    con = connect(tmp_path / 't.db')
    a, b = np.eye(128, dtype=np.float32)[0], np.eye(128, dtype=np.float32)[1]
    pid = con.execute('INSERT INTO person(name) VALUES("A")').lastrowid
    con.execute('INSERT INTO media(id,zip,path,name,kind,size) VALUES(1,"","p1","n","photo",1)')
    con.execute('INSERT INTO media(id,zip,path,name,kind,size) VALUES(2,"","p2","n","photo",1)')
    con.execute('INSERT INTO face(media_id,emb,person_id) VALUES(1,?,?)', (a.tobytes(), pid))
    near = con.execute('INSERT INTO face(media_id,emb) VALUES(2,?)', (a.tobytes(),)).lastrowid
    far = con.execute('INSERT INTO face(media_id,emb) VALUES(2,?)', (b.tobytes(),)).lastrowid
    match_known(con, {2})
    got = dict(con.execute('SELECT id, person_id FROM face').fetchall())
    assert got[near] == pid and got[far] is None


def _lib(tmp_path):
    from photomgr.db import connect
    con = connect(tmp_path / 't.db')
    con.execute("INSERT INTO media(id,zip,path,name,kind,size,taken_at,excluded) VALUES(1,'','library/a.jpg','a.jpg','photo',1,1715774400,1)")
    con.execute("INSERT INTO media(id,zip,path,name,kind,size,taken_at,companion_of) VALUES(2,'','library/a.mov','a.mov','video',1,1715774400,1)")
    con.execute("INSERT INTO media(id,zip,path,name,kind,size,taken_at) VALUES(3,'','library/b.jpg','b.jpg','photo',1,1715774400)")
    con.commit()
    return con


def test_purge_tombstones_trash_and_companion(tmp_path, monkeypatch):
    import photomgr.trash as tr
    con = _lib(tmp_path)
    monkeypatch.setattr(tr, 'DATA', tmp_path); monkeypatch.setattr(tr, 'THUMBS', tmp_path)
    monkeypatch.setattr(tr, 'FACES', tmp_path)
    (tmp_path / 'library').mkdir(); (tmp_path / 'library' / 'a.jpg').write_bytes(b'x'); (tmp_path / '1.jpg').write_bytes(b't')
    con.execute("INSERT INTO album(id,name,created) VALUES(1,'x',0)"); con.execute('INSERT INTO album_item VALUES(1,1)')
    assert tr.purge(con, {3}) == 0          # not in trash: untouched
    assert tr.purge(con) == 2               # photo + its live video
    ex = dict(con.execute('SELECT id, excluded FROM media').fetchall())
    assert ex == {1: 2, 2: 2, 3: 0}
    assert not (tmp_path / 'library' / 'a.jpg').exists() and not (tmp_path / '1.jpg').exists()
    assert con.execute('SELECT COUNT(*) FROM album_item').fetchone()[0] == 0


LIBRARY_SCRIPT = r"""
import os, sys, sqlite3
from pathlib import Path
from PIL import Image
tmp = Path(sys.argv[1])
from photomgr import importer, library, trash
from photomgr.db import connect, read_member

src = tmp / 'phone'; src.mkdir()
ex = Image.Exif(); ex.get_ifd(0x8769)[36867] = '2024:05:01 10:20:30'
Image.new('RGB', (8, 8), 'red').save(src / 'IMG_1.JPG', exif=ex)
Image.new('RGB', (8, 8), 'blue').save(src / 'IMG_2.JPG', exif=ex)
(src / 'IMG_2.MOV').write_bytes(b'live clip')
importer.video_meta = lambda p: (None, None, None)
st = dict(added=0, skipped=0); importer.import_folder(src, st); library.materialize()
assert st['added'] == 3, st
con = connect()
rows = {r['name']: r for r in con.execute('SELECT * FROM media')}
assert all(r['zip'] == '' and r['path'].startswith('2024/2024-05') for r in rows.values()), [dict(r) for r in rows.values()]
assert rows['IMG_2.MOV']['companion_of'] == rows['IMG_2.JPG']['id']
data = (src / 'IMG_1.JPG').read_bytes()
for f in src.iterdir(): f.unlink()          # source gone: library still works
assert read_member('', rows['IMG_1.JPG']['path']) == data
Image.new('RGB', (8, 8), 'red').save(src / 'IMG_1.JPG', exif=ex)
st = dict(added=0, skipped=0); importer.import_folder(src, st)
assert (st['added'], st['skipped']) == (0, 1), st

one = tmp / 'one'; library.export_library(one, ids=[rows['IMG_2.JPG']['id']])
files = sorted(p.name for p in one.rglob('IMG_*'))
assert files == ['IMG_2.JPG', 'IMG_2.MOV'], files
assert sqlite3.connect(one / '_index' / 'photos.db').execute('SELECT COUNT(*) FROM media').fetchone()[0] == 2
assert (one / library.VIEWER).exists() and (one / library.LAUNCHER).exists()
assert (one / '_index' / 'app' / 'photomgr' / 'library.py').exists()
assert 'IMG_2.JPG' in (one / '_index' / 'data.js').read_text(encoding='utf-8')

full = tmp / 'full'; library.export_library(full)
assert len(list(full.rglob('IMG_*'))) == 3
con.execute('UPDATE media SET excluded=1 WHERE id=?', (rows['IMG_1.JPG']['id'],)); con.commit()
trash.purge(con)
library.export_library(full)                # re-export: deleted photo leaves the copy too
assert sorted(p.name for p in full.rglob('IMG_*')) == ['IMG_2.JPG', 'IMG_2.MOV']
try:
    library.export_library(tmp / 'lib' / 'x')
    raise SystemExit('export into the library itself must fail')
except ValueError:
    pass
(tmp / 'busy').mkdir(); (tmp / 'busy' / 'notes.txt').write_text('mine')
try:
    library.export_library(tmp / 'busy'); raise SystemExit('non-empty folder must be refused')
except ValueError:
    pass
print('LIBRARY OK')
"""


def test_library_import_materialize_and_exports(tmp_path):
    import os, subprocess, sys
    env = dict(os.environ, PHOTOMGR_LIBRARY=str(tmp_path / 'lib'), PYTHONPATH=os.getcwd())
    r = subprocess.run([sys.executable, '-c', LIBRARY_SCRIPT, str(tmp_path)], env=env, capture_output=True, text=True)
    assert 'LIBRARY OK' in r.stdout, r.stdout + r.stderr


IN_PLACE_SCRIPT = r"""
import sys
from pathlib import Path
from PIL import Image
from photomgr import importer
from photomgr.db import LIB, connect

trip = LIB / 'Trips' / 'Kyoto'; trip.mkdir(parents=True)
Image.new('RGB', (8, 8), 'red').save(trip / 'a.jpg')
Image.new('RGB', (8, 8), 'blue').save(trip / 'b.jpg')
(trip / 'a.mov').write_bytes(b'live clip')
dng = Path(sys.argv[1]).read_bytes()
(trip / 'b.DNG').write_bytes(dng)            # RAW shot next to its JPEG
(trip / 'c.dng').write_bytes(dng)            # RAW on its own
importer.video_meta = lambda p: (None, None, None)
st = dict(added=0, skipped=0); importer.import_folder(LIB, st)
assert st['added'] == 5, st
rows = {r['path']: r for r in connect().execute('SELECT * FROM media')}
assert set(rows) == {'Trips/Kyoto/' + n for n in ('a.jpg', 'b.jpg', 'a.mov', 'b.DNG', 'c.dng')}, rows
assert all(r['zip'] == '' for r in rows.values())
assert rows['Trips/Kyoto/a.mov']['companion_of'] == rows['Trips/Kyoto/a.jpg']['id']
assert rows['Trips/Kyoto/b.DNG']['companion_of'] == rows['Trips/Kyoto/b.jpg']['id']
assert rows['Trips/Kyoto/c.dng']['companion_of'] is None
from datetime import datetime
assert datetime.fromtimestamp(rows['Trips/Kyoto/c.dng']['taken_at']).year == 2023  # date from the RAW's EXIF
assert sorted(p.name for p in trip.iterdir()) == ['a.jpg', 'a.mov', 'b.DNG', 'b.jpg', 'c.dng']  # nothing moved
(LIB / '_index' / 'thumbs').mkdir(parents=True, exist_ok=True)
Image.new('RGB', (8, 8)).save(LIB / '_index' / 'thumbs' / '1.jpg')  # generated files are never indexed
st = dict(added=0, skipped=0); importer.import_folder(LIB, st)
assert st['added'] == 0, st
(trip / 'a.jpg').unlink()                    # deleted in Explorer
st = dict(added=0, skipped=0); importer.import_folder(LIB, st)
assert st.get('removed') == 1, st
rows = {r['path']: r for r in connect().execute('SELECT * FROM media')}
assert rows['Trips/Kyoto/a.jpg']['excluded'] == 2
assert (trip / 'a.mov').exists() and rows['Trips/Kyoto/a.mov']['companion_of'] is None  # still on disk: kept
import io, zipfile                           # a plain zip (Drive folder download) imports like a folder
for m in (importer.places, importer.thumbs, importer.faces, importer.webvideo):
    m.run = lambda: None
importer.library.write_viewer = lambda: None
buf = io.BytesIO(); Image.new('RGB', (8, 8), 'green').save(buf, 'JPEG')
zp = LIB.parent / 'drive.zip'
with zipfile.ZipFile(zp, 'w') as z:
    z.writestr('Trip/z.jpg', buf.getvalue())
st = {}; importer.run(zp, st)
assert st['added'] == 1, st
assert [p.name for p in LIB.rglob('z.jpg')] == ['z.jpg'], list(LIB.rglob('*'))
print('IN PLACE OK')
"""


def test_existing_folder_is_indexed_in_place(tmp_path):
    import os, subprocess, sys
    env = dict(os.environ, PHOTOMGR_LIBRARY=str(tmp_path / 'lib'), PYTHONPATH=os.getcwd())
    dng = os.path.join(os.path.dirname(__file__), 'data', 'tiny.dng')
    r = subprocess.run([sys.executable, '-c', IN_PLACE_SCRIPT, dng], env=env, capture_output=True, text=True)
    assert 'IN PLACE OK' in r.stdout, r.stdout + r.stderr


def test_raw_thumbnail(tmp_path):
    from pathlib import Path
    from photomgr.thumbs import make_thumb
    data = (Path(__file__).parent / 'data' / 'tiny.dng').read_bytes()
    out = tmp_path / 't.jpg'
    make_thumb(data, 'photo', out, name='x.DNG')
    from PIL import Image
    r, g, b = Image.open(out).convert('RGB').getpixel((5, 5))
    assert r > 200 and g < 60  # the fixture's red sensor sites are lit
