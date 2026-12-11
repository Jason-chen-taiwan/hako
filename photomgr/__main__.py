"""python -m photomgr [--lib <library folder>] <step> ...

serve [library]    open the manager (remembers the last library)
import <source>    add a folder of photos or Takeout zip(s) to the library
export <target>    copy the whole library to target as a new library
migrate <old data> one-time: turn the old work folder + an export already moved into --lib into a library
ingest|places|thumbs|faces|web|all   single pipeline steps
"""
import os
import sys
from pathlib import Path

LAST = Path.home() / '.photomgr-library'


def use_library(path):
    path = Path(path).resolve()
    os.environ['PHOTOMGR_LIBRARY'] = str(path)
    LAST.write_text(str(path), encoding='utf-8')


def main(argv):
    if '--lib' in argv:
        i = argv.index('--lib')
        use_library(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    step = argv[0] if argv else 'help'
    if step == 'serve' and len(argv) > 1:
        use_library(argv[1])
    elif 'PHOTOMGR_LIBRARY' not in os.environ and LAST.exists() and step in ('serve', 'import', 'export'):
        use_library(LAST.read_text(encoding='utf-8').strip())
    if step in ('serve', 'import', 'export') and 'PHOTOMGR_LIBRARY' not in os.environ:
        sys.exit('No library yet. Pick a folder for it, e.g.:  python -m photomgr --lib D:\\Photos serve')

    if step == 'ingest':
        from . import ingest
        ingest.run(include_locked='--include-locked' in argv)
    elif step == 'places':
        from . import places
        places.run()
    elif step == 'thumbs':
        from . import thumbs
        thumbs.run()
    elif step == 'faces':
        from . import faces
        faces.run()
    elif step == 'web':
        from . import webvideo
        webvideo.run()
    elif step == 'all':
        for s in ('ingest', 'places', 'thumbs', 'faces', 'web'):
            main([s] + argv[1:])
    elif step == 'serve':
        import uvicorn
        print('相簿：', os.environ.get('PHOTOMGR_LIBRARY', '(尚未建立相簿資料夾)'))
        print('open http://127.0.0.1:8000')
        uvicorn.run('photomgr.app:app', host='127.0.0.1', port=8000)
    elif step == 'import':
        from . import importer
        state = {}
        importer.run(argv[1], state)
        print(state)
    elif step == 'export':
        from . import library
        print('exported', library.export_library(argv[1]))
    elif step == 'migrate':
        from . import library
        library.migrate(argv[1])
    else:
        print(__doc__)
        if step != 'help':
            sys.exit(f'unknown step: {step}')


main(sys.argv[1:])
