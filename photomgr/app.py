import io
import json
import mimetypes
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import importer, library, trash
from .db import LIB, connect, read_member
from .export import UI, build_data
from .faces import FACES
from .thumbs import THUMBS, load_image
from .webvideo import WEB
from PIL import Image

app = FastAPI()
OK = {'127.0.0.1:8000', 'localhost:8000'}


@app.middleware('http')
async def local_only(req, call_next):
    o = req.headers.get('origin')
    if req.headers.get('host') not in OK or (o and o.split('//')[-1] not in OK):
        return Response(status_code=403)
    if req.method == 'POST':
        DIRTY.set()
    return await call_next(req)


DIRTY = threading.Event()


def keep_viewer_fresh():
    # the read-only page in the library follows the manager's edits (names, trash, albums ...)
    while LIB:
        DIRTY.wait()
        time.sleep(15)
        DIRTY.clear()
        try:
            library.write_viewer()
        except Exception as e:
            print('viewer update failed:', e)


threading.Thread(target=keep_viewer_fresh, daemon=True).start()


THUMBS.mkdir(parents=True, exist_ok=True)
FACES.mkdir(parents=True, exist_ok=True)
app.mount('/thumbs', StaticFiles(directory=THUMBS), name='thumbs')
app.mount('/faces', StaticFiles(directory=FACES), name='faces')
STATE = {}


@app.get('/')
def index():
    return FileResponse(UI, headers={'Cache-Control': 'no-cache'})  # updates show up without a hard refresh


@app.get('/data.js')
def data():
    body = 'window.DATA=' + json.dumps(build_data(connect(), True), ensure_ascii=False) + ';'
    return Response(body, media_type='application/javascript')


BROWSER_IMAGES = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}


@app.get('/media/{mid}')
def media(mid: int):
    r = connect().execute('SELECT zip, path, web, kind FROM media WHERE id=?', (mid,)).fetchone()
    if not r:
        raise HTTPException(404)
    if r['web'] == 2 and (WEB / f'{mid}.mp4').exists():  # HEVC original: serve the H.264 copy (Range-capable)
        return FileResponse(WEB / f'{mid}.mp4', media_type='video/mp4')
    # ponytail: whole file in memory, no Range support; fine for phone videos, add streaming if seeking matters
    data = read_member(r['zip'], r['path'])
    if r['kind'] == 'photo' and Path(r['path']).suffix.lower() not in BROWSER_IMAGES:  # HEIC, HEIF, RAW
        buf = io.BytesIO()
        load_image(data, r['path']).save(buf, 'JPEG', quality=90)
        return Response(buf.getvalue(), media_type='image/jpeg')
    return Response(data, media_type=mimetypes.guess_type(r['path'])[0] or 'application/octet-stream')


@app.post('/api/person/{pid}')
def person(pid: int, body: dict = Body(...)):
    with connect() as c:
        if 'name' in body:
            c.execute('UPDATE person SET name=? WHERE id=?', (body['name'] or None, pid))
        if 'hidden' in body:
            c.execute('UPDATE person SET hidden=? WHERE id=?', (int(body['hidden']), pid))


@app.post('/api/merge')
def merge(body: dict = Body(...)):
    with connect() as c:
        c.execute('UPDATE face SET person_id=? WHERE person_id=?', (body['dst'], body['src']))
        c.execute('DELETE FROM person WHERE id=?', (body['src'],))


@app.post('/api/face/{fid}/remove')
def remove_face(fid: int):
    with connect() as c:
        c.execute('UPDATE face SET person_id=NULL WHERE id=?', (fid,))


@app.post('/api/media/{mid}/exclude')
def exclude(mid: int, body: dict = Body(...)):
    with connect() as c:
        c.execute('UPDATE media SET excluded=? WHERE id=? AND excluded<2', (int(bool(body['excluded'])), mid))


@app.post('/api/export')
def start_export(body: dict = Body(...)):
    if STATE.get('running') or IMPORT.get('running'):
        raise HTTPException(409, '匯出進行中')
    STATE.clear()
    STATE.update(running=True, done=0, total=0)

    def job():
        try:
            library.export_library(Path(body['target'].strip().strip('"')), body.get('ids'), STATE)
            STATE['finished'] = True
        except Exception as e:
            STATE['error'] = str(e)
        STATE['running'] = False

    threading.Thread(target=job, daemon=True).start()


@app.get('/api/export')
def export_state():
    return STATE


IMPORT = {}


def run_import(source):
    IMPORT.clear()
    IMPORT.update(running=True, stage='準備中', done=0, total=0, added=0, skipped=0)

    def job():
        try:
            importer.run(source, IMPORT)
            IMPORT['finished'] = True
        except Exception as e:
            IMPORT['error'] = str(e)
        IMPORT['running'] = False

    threading.Thread(target=job, daemon=True).start()


@app.on_event('startup')
def scan_library():
    # Photos put into the library folder by hand (or the folder someone already had) show up on start.
    if LIB:
        run_import(str(LIB))


@app.post('/api/import')
def start_import(body: dict = Body(...)):
    if IMPORT.get('running') or STATE.get('running'):
        raise HTTPException(409, '匯入或匯出進行中')
    run_import(body['source'].strip().strip('"'))


@app.get('/api/import')
def import_state():
    return IMPORT


FLAGS = {'fav', 'archived', 'excluded'}  # excluded = 垃圾桶 (kept in the zip, skipped on export)


@app.post('/api/media')
def update_media(body: dict = Body(...)):
    ids = [int(i) for i in body.get('ids', [])]
    with connect() as c:
        for k in FLAGS & body.keys():
            v = int(bool(body[k]))  # never 2: permanent delete only via /api/trash/empty
            c.executemany(f'UPDATE media SET {k}=? WHERE id=? AND excluded<2', [(v, i) for i in ids])
        if 'caption' in body:
            c.executemany('UPDATE media SET caption=? WHERE id=?', [(body['caption'] or None, i) for i in ids])


@app.post('/api/trash/empty')
def empty_trash(body: dict = Body(...)):
    ids = body.get('ids')
    return {'deleted': trash.purge(connect(), None if ids is None else {int(i) for i in ids})}


@app.get('/api/info/{mid}')
def info(mid: int):
    r = connect().execute('SELECT zip, path, size, kind FROM media WHERE id=?', (mid,)).fetchone()
    if not r:
        raise HTTPException(404)
    out = {'size': r['size']}
    if r['kind'] == 'photo':
        try:
            with Image.open(io.BytesIO(read_member(r['zip'], r['path']))) as im:
                out['w'], out['h'] = im.size
                ex = im.getexif()
                sub = ex.get_ifd(0x8769)
                out['camera'] = ' '.join(str(ex.get(t, '')).strip('\x00 ') for t in (0x010F, 0x0110)).strip()
                for key, tag in (('f', 0x829D), ('exp', 0x829A), ('focal', 0x920A), ('iso', 0x8827)):
                    if tag in sub:
                        out[key] = float(sub[tag]) if key != 'iso' else int(sub[tag])
        except Exception:
            pass  # unreadable EXIF: panel shows what it has
    return out


@app.post('/api/album')
def new_album(body: dict = Body(...)):
    with connect() as c:
        aid = c.execute('INSERT INTO album(name, created) VALUES(?, ?)',
                        ((body.get('name') or '未命名相簿').strip(), int(time.time()))).lastrowid
        c.executemany('INSERT OR IGNORE INTO album_item VALUES(?, ?)', [(aid, int(i)) for i in body.get('ids', [])])
    return {'id': aid}


@app.post('/api/album/{aid}')
def edit_album(aid: int, body: dict = Body(...)):
    with connect() as c:
        if body.get('delete'):
            c.execute('DELETE FROM album_item WHERE album_id=?', (aid,))
            c.execute('DELETE FROM album WHERE id=?', (aid,))
            return
        if body.get('name'):
            c.execute('UPDATE album SET name=? WHERE id=?', (body['name'].strip(), aid))
        c.executemany('INSERT OR IGNORE INTO album_item VALUES(?, ?)', [(aid, int(i)) for i in body.get('add', [])])
        c.executemany('DELETE FROM album_item WHERE album_id=? AND media_id=?', [(aid, int(i)) for i in body.get('remove', [])])
