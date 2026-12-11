import io
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pillow_heif
from PIL import Image, ImageOps

from .db import DATA, connect, log_error, read_member

pillow_heif.register_heif_opener()
THUMBS = DATA / 'thumbs'


def load_image(data):
    return ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB')


def make_thumb(data, kind, out, size=400):
    if kind == 'video':
        tmp = out.with_suffix('.tmp')
        tmp.write_bytes(data)  # mp4 moov atom may be at the end: ffmpeg needs a seekable file
        try:
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(tmp), '-frames:v', '1',
                            '-vf', f'scale={size}:{size}:force_original_aspect_ratio=decrease',
                            '-f', 'image2', str(out)], check=True)
        finally:
            tmp.unlink(missing_ok=True)
    else:
        im = load_image(data)
        im.thumbnail((size, size))
        im.save(out, 'JPEG', quality=80)


def run():
    THUMBS.mkdir(parents=True, exist_ok=True)
    con = connect()
    rows = con.execute('SELECT id, zip, path, kind FROM media '
                       'WHERE thumb=0 AND error IS NULL AND companion_of IS NULL').fetchall()

    def work(r):
        try:
            make_thumb(read_member(r['zip'], r['path']), r['kind'], THUMBS / f"{r['id']}.jpg")
            return r['id'], None
        except Exception as e:
            return r['id'], e

    with ThreadPoolExecutor(8) as ex:
        for i, (mid, err) in enumerate(ex.map(work, rows)):
            if err:
                log_error(con, mid, err)
            else:
                con.execute('UPDATE media SET thumb=1 WHERE id=?', (mid,))
            if i % 200 == 0:
                con.commit()
                print(f'thumbs: {i}/{len(rows)}')
    con.commit()
    print('thumbs: done', len(rows))
