"""One-time setup of the RVC base models: download (pinned + checked), open safely, save as .safetensors.

Run with the RVC venv's Python:  .venv-rvc\\Scripts\\python.exe -I rvc_worker\\setup_models.py models\\rvc_base
"""

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import basemodels  # noqa: E402
from basemodels import HUBERT, MANIFEST, RMVPE  # noqa: E402


def main(base_dir, keep_downloads=False):
    from safetensors.torch import save_file

    import hubert
    import rmvpe
    from safeload import save_json

    base_dir = Path(base_dir)
    if basemodels.ready(base_dir):
        print("RVC base models are ready in %s" % base_dir)
        return 0
    dl = base_dir / "download"
    paths = {}
    for b in (HUBERT, RMVPE):
        print("Getting %s ..." % b.name, file=sys.stderr)
        paths[b.name] = basemodels.download(b, dl, basemodels._print_progress)   # size + SHA-256 checked

    manifest = {}
    basemodels.phase("install", "Converting the RVC base models")
    print("Converting HuBERT ...", file=sys.stderr)
    sd, cfg = hubert.convert(paths[HUBERT.name])
    out = base_dir / HUBERT.out
    save_file(sd, str(out), metadata={"model": "hubert", "source_sha256": HUBERT.sha256,
                                      **{k: str(v) for k, v in cfg.items()}})
    manifest[HUBERT.out] = {"source": HUBERT.name, "source_sha256": HUBERT.sha256, "size": out.stat().st_size,
                            "config": cfg}
    print("Converting RMVPE ...", file=sys.stderr)
    sd = rmvpe.convert(paths[RMVPE.name])
    out = base_dir / RMVPE.out
    save_file(sd, str(out), metadata={"model": "rmvpe", "source_sha256": RMVPE.sha256})
    manifest[RMVPE.out] = {"source": RMVPE.name, "source_sha256": RMVPE.sha256, "size": out.stat().st_size}
    save_json(base_dir / MANIFEST, manifest)
    if not keep_downloads:
        shutil.rmtree(dl, ignore_errors=True)    # the pickles aren't needed any more
    print("RVC base models are ready in %s" % base_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], keep_downloads="--keep" in sys.argv))
