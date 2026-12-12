import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import piexif
from PIL import Image

from .thumbs import THUMBS

UI = Path(__file__).parent / 'ui' / 'index.html'
XMP = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
       '<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:subject><rdf:Bag>{}</rdf:Bag>'
       '</dc:subject></rdf:Description></rdf:RDF></x:xmpmeta>')


def safe(s):
    return re.sub(r'[\\/:*?"<>|]', '_', s).strip(' .')


def local_month(ts):
    d = datetime.fromtimestamp(ts)
    return d.year, d.month


def month_folders(rows):
    cities = defaultdict(Counter)
    for r in rows:
        if r['taken_at'] is not None:
            c = cities[local_month(r['taken_at'])]
            if r['place']:
                c[r['place'].split(',')[0]] += 1
    out = {}
    for (y, m), c in cities.items():
        top = c.most_common(1)
        out[(y, m)] = f'{y}/{y}-{m:02d}' + (f'_{safe(top[0][0])}' if top else '')
    return out


def person_names(con):
    out = defaultdict(set)
    for r in con.execute('SELECT f.media_id, p.name FROM face f JOIN person p ON p.id = f.person_id '
                         'WHERE p.name IS NOT NULL AND p.hidden = 0'):
        out[r[0]].add(r[1])
    return {k: sorted(v) for k, v in out.items()}


def aspect(mid):
    # thumbnail width/height; drives the justified photo grid. Read once, then stored in media.aspect.
    try:
        with Image.open(THUMBS / f'{mid}.jpg') as im:
            return round(im.width / im.height, 3)
    except OSError:
        return None  # no thumb yet: show square now, measure next time


def build_data(con, app_mode):
    paths = dict(con.execute("SELECT id, path FROM media WHERE zip=''").fetchall())
    src = (lambda i: f'media/{i}') if app_mode else paths.get  # offline page: files beside it
    ppl = defaultdict(set)
    for r in con.execute('SELECT f.media_id, f.person_id FROM face f JOIN person p ON p.id = f.person_id '
                         'WHERE p.hidden = 0' + ('' if app_mode else ' AND p.name IS NOT NULL')):
        ppl[r[0]].add(r[1])
    live = {r[0]: r[1] for r in con.execute("SELECT companion_of, id FROM media WHERE companion_of IS NOT NULL AND kind='video'")}
    raws = {r[0]: r[1] for r in con.execute("SELECT companion_of, id FROM media WHERE companion_of IS NOT NULL AND kind='photo'")}
    webs = dict(con.execute("SELECT id, web FROM media WHERE kind='video'").fetchall())
    items, measured = [], []
    for r in con.execute('SELECT * FROM media WHERE companion_of IS NULL AND error IS NULL'
                         + (' AND excluded < 2' if app_mode else ' AND excluded = 0') + ' ORDER BY taken_at'):
        it = {'id': r['id'], 'k': r['kind'][0], 't': r['taken_at'], 'lat': r['lat'], 'lon': r['lon'],
              'pl': r['place'], 'ppl': sorted(ppl[r['id']]), 'x': r['excluded'], 'src': src(r['id']),
              'a': r['aspect'] or 1, 'n': r['name'], 's': r['size'],
              'f': r['fav'], 'ar': r['archived'], 'c': r['caption']}
        if r['aspect'] is None and (a := aspect(r['id'])):
            it['a'] = a
            measured.append((a, r['id']))
        if r['slow']:
            it['sl'] = r['slow']
        if r['id'] in raws and src(raws[r['id']]):
            it['raw'] = src(raws[r['id']])
        if r['id'] in live and src(live[r['id']]):
            it['live'] = src(live[r['id']])
        if not app_mode:  # offline page: play the H.264 copy where the original is HEVC
            if r['web'] == 2:
                it['pv'] = f"_index/web/{r['id']}.mp4"
            if r['id'] in live and webs.get(live[r['id']]) == 2:
                it['lpv'] = f"_index/web/{live[r['id']]}.mp4"
        items.append(it)
    if measured:
        with con:
            con.executemany('UPDATE media SET aspect=? WHERE id=?', measured)
    people = [dict(r) for r in con.execute(
        'SELECT id, name, hidden FROM person' + ('' if app_mode else ' WHERE name IS NOT NULL AND hidden = 0'))]
    shown = {it['id'] for it in items}
    albums = [{'id': a['id'], 'name': a['name'], 'ids': [m for (m,) in con.execute(
        'SELECT media_id FROM album_item WHERE album_id=?', (a['id'],)) if m in shown]}
        for a in con.execute('SELECT id, name FROM album ORDER BY created DESC')]
    data = {'app': app_mode, 'thumbs': 'thumbs/' if app_mode else '_index/thumbs/',
            'items': items, 'people': people, 'albums': albums}
    if app_mode:
        from .db import LIB
        data['lib'] = str(LIB) if LIB else None
        data['faces'] = [list(r) for r in con.execute('SELECT id, media_id, person_id FROM face')]
    return data


def tag(part, dest, names):
    if not names:
        return
    if dest.suffix.lower() in ('.jpg', '.jpeg'):
        try:
            ex = piexif.load(str(part))
            ex['0th'][piexif.ImageIFD.XPKeywords] = tuple(';'.join(names).encode('utf-16le') + b'\0\0')
            piexif.insert(piexif.dump(ex), str(part))
            return
        except Exception:
            pass  # odd EXIF: fall back to a sidecar
    li = ''.join(f'<rdf:li>{escape(n)}</rdf:li>' for n in names)
    dest.with_suffix('.xmp').write_text(XMP.format(li), encoding='utf-8')
