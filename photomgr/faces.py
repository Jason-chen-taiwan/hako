import urllib.request

import cv2
import numpy as np
from sklearn.cluster import AgglomerativeClustering

from .db import DATA, connect, log_error, read_member
from .thumbs import load_image

FACES = DATA / 'faces'
MODELS = DATA / 'models'
ZOO = 'https://github.com/opencv/opencv_zoo/raw/main/models/'
YUNET = ZOO + 'face_detection_yunet/face_detection_yunet_2023mar.onnx'
SFACE = ZOO + 'face_recognition_sface/face_recognition_sface_2021dec.onnx'
MAX_SIDE = 1600   # detection resolution
MIN_FACE = 40     # px at MAX_SIDE; smaller faces are too blurry to recognize
EMPTY = np.array([], np.uint8)


def model(url):
    p = MODELS / url.rsplit('/', 1)[-1]
    if not p.exists():
        MODELS.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, p)
    return np.fromfile(p, np.uint8)  # bytes, not path: OpenCV cannot open non-ASCII paths on Windows


def cluster(embs, threshold=0.5, min_size=3):
    # Average-linkage on cosine distance. DBSCAN chained ~85% of real faces into one cluster;
    # average linkage at 0.5 (mean similarity >= 0.5) gave visually pure clusters on this library.
    # ponytail: O(n^2) memory, fine for ~10k faces; switch to chunked/ANN clustering beyond that
    if len(embs) < 2:
        return np.full(len(embs), -1)
    lab = AgglomerativeClustering(n_clusters=None, metric='cosine', linkage='average',
                                  distance_threshold=threshold).fit_predict(embs)
    sizes = np.bincount(lab)
    return np.where(sizes[lab] >= min_size, lab, -1)


def match_known(con, media_ids, threshold=0.5):
    # New faces (from just-processed media only, so faces removed in the UI stay removed)
    # join the existing person whose mean embedding is closest, if similar enough.
    known = con.execute('SELECT person_id, emb FROM face WHERE person_id IS NOT NULL').fetchall()
    new = [r for r in con.execute('SELECT id, media_id, emb FROM face WHERE person_id IS NULL')
           if r['media_id'] in media_ids]
    if not known or not new:
        return
    pids = sorted({r['person_id'] for r in known})
    col = {p: i for i, p in enumerate(pids)}
    cent = np.zeros((len(pids), 128), np.float32)
    for r in known:
        cent[col[r['person_id']]] += np.frombuffer(r['emb'], np.float32)
    cent /= np.linalg.norm(cent, axis=1, keepdims=True)
    sims = np.stack([np.frombuffer(r['emb'], np.float32) for r in new]) @ cent.T
    best = sims.argmax(1)
    with con:
        for r, b, s in zip(new, best, sims[np.arange(len(new)), best]):
            if s >= threshold:
                con.execute('UPDATE face SET person_id=? WHERE id=?', (pids[b], r['id']))


def assign_clusters(con, media_ids=()):
    # ponytail: only unassigned faces get clustered; faces removed in UI may rejoin a new cluster on rerun
    match_known(con, set(media_ids))
    rows = con.execute('SELECT id, emb FROM face WHERE person_id IS NULL').fetchall()
    if not rows:
        return
    embs = np.stack([np.frombuffer(r['emb'], np.float32) for r in rows])
    labels = cluster(embs)
    pid = {}
    with con:
        for r, lab in zip(rows, labels):
            if lab == -1:
                continue
            if lab not in pid:
                pid[lab] = con.execute('INSERT INTO person(name) VALUES(NULL)').lastrowid
            con.execute('UPDATE face SET person_id=? WHERE id=?', (pid[lab], r['id']))
    print(f'faces: {len(pid)} new clusters from {len(rows)} faces')


def run():
    con = connect()
    rows = con.execute("SELECT id, zip, path FROM media "
                       "WHERE kind='photo' AND faces_done=0 AND error IS NULL").fetchall()
    if not rows:
        return  # nothing new: skip loading models and re-clustering on every start
    FACES.mkdir(parents=True, exist_ok=True)
    det = cv2.FaceDetectorYN.create('onnx', model(YUNET), EMPTY, (320, 320), 0.9)
    rec = cv2.FaceRecognizerSF.create('onnx', model(SFACE), EMPTY)
    for i, r in enumerate(rows):
        try:
            im = load_image(read_member(r['zip'], r['path']), r['path'])
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            img = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
            det.setInputSize((img.shape[1], img.shape[0]))
            found = det.detect(img)[1]
            for f in [] if found is None else found:
                if f[2] < MIN_FACE or f[3] < MIN_FACE:
                    continue
                crop = rec.alignCrop(img, f)
                emb = rec.feature(crop).flatten().astype(np.float32)
                emb /= np.linalg.norm(emb)
                x, y, w, h = (int(v) for v in f[:4])
                fid = con.execute('INSERT INTO face(media_id,x,y,w,h,emb) VALUES(?,?,?,?,?,?)',
                                  (r['id'], x, y, w, h, emb.tobytes())).lastrowid
                (FACES / f'{fid}.jpg').write_bytes(cv2.imencode('.jpg', crop)[1].tobytes())
        except Exception as e:
            log_error(con, r['id'], e)
        con.execute('UPDATE media SET faces_done=1 WHERE id=?', (r['id'],))
        if i % 100 == 0:
            con.commit()
            print(f'faces: {i}/{len(rows)}')
    con.commit()
    assign_clusters(con, [r['id'] for r in rows])
