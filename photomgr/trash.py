"""Empty the trash: media.excluded 0 = normal, 1 = in trash, 2 = permanently deleted.

Deleted rows stay as tombstones (path kept) so re-running ingest/import never brings them back.
Takeout zips are never modified: the original bytes remain inside them.
"""
from .db import DATA, LIB, connect
from .faces import FACES
from .thumbs import THUMBS
from .webvideo import WEB


def purge(con, ids=None):
    """Permanently delete trashed media (all of the trash, or only `ids`). Returns how many."""
    rows = [r['id'] for r in con.execute('SELECT id FROM media WHERE excluded=1')
            if ids is None or r['id'] in ids]
    if not rows:
        return 0
    # live-photo videos ride along with their photo
    rows += [r['id'] for r in con.execute(
        f"SELECT id FROM media WHERE companion_of IN ({','.join('?' * len(rows))})", rows)]
    marks = ','.join('?' * len(rows))
    files = [THUMBS / f'{i}.jpg' for i in rows] + [WEB / f'{i}.mp4' for i in rows]
    files += [FACES / f'{f}.jpg' for (f,) in con.execute(f'SELECT id FROM face WHERE media_id IN ({marks})', rows)]
    files += [(LIB or DATA) / p for (p,) in con.execute(f"SELECT path FROM media WHERE zip='' AND id IN ({marks})", rows)]
    with con:
        con.execute(f'DELETE FROM face WHERE media_id IN ({marks})', rows)
        con.execute(f'DELETE FROM album_item WHERE media_id IN ({marks})', rows)
        con.execute(f'UPDATE media SET excluded=2, fav=0, archived=0, caption=NULL WHERE id IN ({marks})', rows)
    for f in files:
        f.unlink(missing_ok=True)
    return len(rows)


if __name__ == '__main__':
    print('deleted', purge(connect()))
