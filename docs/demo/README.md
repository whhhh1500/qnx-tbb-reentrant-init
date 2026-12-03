# Demo video

`qnx-tbb-demo.mp4`: 2:49, 1920x1080 H.264 + AAC, English narration (offline flite TTS via ffmpeg, voice `slt`) with burned-in captions.

- `capture_qemu_run.sh`: boots the QNX 8.0 x86_64 QEMU image built by `scripts/qemu_validate.sh`, runs the stock and
  patched programs and writes `capture/transcript.txt` (elapsed seconds since QEMU start). Recorded 2026-12-03.
- `capture/linux_repro.txt`: `repro/run.sh` on the stock and patched Linux builds.
- `make_video.py`: renders all frames from those files, `reentrant-init.patch` and `logs/`, and encodes the video
  (`python3 docs/demo/make_video.py`; scratch files go to `docs/demo/build/`).
