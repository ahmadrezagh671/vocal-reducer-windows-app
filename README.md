# Vocal Reducer App

A small Windows app that lowers or removes the vocals in a song, using [Demucs](https://github.com/facebookresearch/demucs).
It runs on your own PC, so your songs are never uploaded.

![Screenshot](docs/screenshot.png)

## Requirements

- Windows 10/11 (64-bit)
- 4 GB free space (8 GB for GPU)
- Internet for the first setup (about 1 GB for CPU, 3-4 GB for GPU)
- NVIDIA GPU is optional, but much faster

## Install

Get `VocalReducerApp-Setup-1.0.exe` from the Releases page, or build it yourself with `build_installer.bat`.
To run from source, use `start.bat`.

On first launch, open the Setup page and click **Download and install**. It takes 10-20 minutes.

The installer isn't code-signed, so Windows SmartScreen may warn you.

## Usage

1. Add files or a folder.
2. Pick the output folder, GPU or CPU, and the vocal volume (0% removes vocals).
3. Press **Start**.

For each song you get the vocals (WAV), the instrumental (WAV) and a reduced-vocals MP3.
Tags, cover art and lyrics are copied over too.

If something breaks, try **Repair** on the Setup page, or check the Activity page.

## Tests

Needs FFmpeg and numpy:

```
python tests/test_pipeline.py
```

## Contact

[Open an issue](https://github.com/ahmadrezagh671/vocal-reducer-windows-app/issues) or email ahmadrezagh671@gmail.com.

## License

MIT. Demucs, PyTorch, Python and FFmpeg have their own licenses.
