"""Browser-playable copies of videos. Chrome often cannot decode HEVC (most newer iPhone videos),
so those get an H.264 MP4 copy in data/web/<id>.mp4; originals are never touched.

media.web: 0 = not checked, 1 = original plays as-is, 2 = copy in data/web, 3 = conversion failed.
media.slow: playback rate for iPhone slow-motion clips (0 = normal). The file itself plays at normal
speed; slow-mo is the high frame rate plus Apple's full-frame-rate-playback-intent=0, which the viewer applies.
"""
import json
import subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from .db import DATA, connect, read_member

WEB = DATA / 'web'
PLAYABLE = {'h264', 'vp8', 'vp9', 'av1'}


def probe(path):
    """(video codec, slow-motion playback rate or 0)."""
    out = subprocess.run(['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_streams', '-show_format',
                          '-select_streams', 'v:0', str(path)], capture_output=True).stdout
    j = json.loads(out or b'{}')
    s = (j.get('streams') or [{}])[0]
    n, _, d = s.get('avg_frame_rate', '0/0').partition('/')
    fps = int(n) / int(d) if d and int(d) else 0
    # Recent iPhones tag real slow-mo with intent 0 (high-fps "normal" video gets 1); older ones have no tag.
    intent = (j.get('format', {}).get('tags') or {}).get('com.apple.quicktime.full-frame-rate-playback-intent')
    slow = round(max(30 / fps, 0.125), 3) if fps >= 100 and intent != '1' else 0
    return s.get('codec_name'), slow


def file_of(r):
    """Path of a row's file when it is on disk (library or import folder), else None."""
    from .db import LIB
    return (LIB or DATA) / r['path'] if r['zip'] == '' else Path(r['path']) if r['zip'] == '@file' else None


def encode(src, dst):
    # NVENC first (RTX GPU); fall back to the CPU encoder on machines without it.
    # ponytail: fixed 1080p-max / quality 26; expose if someone wants smaller or sharper copies
    scale = ['-vf', "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"]
    for enc in (['-c:v', 'h264_nvenc', '-preset', 'p5', '-cq', '26'], ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24']):
        r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(src), *scale, *enc, '-pix_fmt', 'yuv420p',
                            '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', '-map_metadata', '0', str(dst)])
        if r.returncode == 0:
            return
    raise RuntimeError('ffmpeg failed')


def work(r):
    tmp = WEB / f"{r['id']}.src"
    try:
        tmp.write_bytes(read_member(r['zip'], r['path']))
        c, slow = probe(tmp)
        if c in PLAYABLE:
            return r['id'], 1, slow
        out = WEB / f"{r['id']}.mp4"
        encode(tmp, out.with_suffix('.part.mp4'))
        out.with_suffix('.part.mp4').replace(out)
        return r['id'], 2, slow
    except Exception:
        return r['id'], 3, None
    finally:
        tmp.unlink(missing_ok=True)


def run():
    WEB.mkdir(parents=True, exist_ok=True)
    con = connect()
    rows = con.execute("SELECT id, zip, path FROM media WHERE kind='video' AND web=0 AND excluded<2").fetchall()
    with ThreadPoolExecutor(3) as ex:  # NVENC allows a few parallel sessions; zip reads are serialized anyway
        for i, (mid, state, slow) in enumerate(ex.map(work, rows), 1):
            con.execute('UPDATE media SET web=?, slow=? WHERE id=?', (state, slow, mid))
            con.commit()
            if i % 20 == 0 or i == len(rows):
                print(f'web: {i}/{len(rows)}', flush=True)
    # videos checked before slow-mo detection existed
    for r in con.execute("SELECT id, zip, path FROM media WHERE kind='video' AND web>0 AND slow IS NULL AND excluded<2").fetchall():
        f = file_of(r)
        if f and f.exists():
            con.execute('UPDATE media SET slow=? WHERE id=?', (probe(f)[1], r['id']))
    con.commit()
