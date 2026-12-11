# Contributing

Thanks for helping. Issues and pull requests are welcome, in English or 繁體中文.

## Set up

```bat
git clone https://github.com/Jason-chen-taiwan/hako.git
cd hako
python -m pip install -r requirements.txt
python -m pytest -q
```

You also need ffmpeg and ffprobe on `PATH`.

To try the app against a test library without touching your real one:

```bat
python -m photomgr --lib %TEMP%\hako-test import C:\some\photos
python -m photomgr --lib %TEMP%\hako-test serve
```

`--lib` also changes the remembered library, so open your real library again afterwards.

## Ground rules

- **Never modify a user's source files.** Imports copy files in. Only trash purge deletes files,
  and only inside the library.
- **The library must stay portable.** Store paths relative to the library folder, and keep
  everything Hako needs inside `_index/`.
- **Keep it local.** Do not add a feature that uploads photos or metadata anywhere.
- **Handle non-ASCII paths.** On Windows, OpenCV cannot open file paths with non-ASCII characters,
  so pass it bytes (`cv2.imdecode`) instead of paths.
- Keep changes small, and add a test in `tests/` for new logic.
- The UI is one file, `photomgr/ui/index.html`, with no build step. Please keep it that way.

## Pull requests

1. Make a branch from `main`.
2. Run `python -m pytest -q`.
3. In the pull request, say what changed and how you checked it. Add a screenshot for UI changes,
   but never with real people's photos in it.
