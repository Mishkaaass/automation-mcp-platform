"""Combine actual Playwright recordings and checksum the observed CI evidence."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path)
    args=parser.parse_args()
    root=args.evidence.resolve()
    media=root/"media"
    clips=("support-walkthrough.webm","support-handoff.webm","business-walkthrough.webm")
    required=("support-acceptance.json","support-handoff.json","business-acceptance.json",
              "distributed-support.json","live-model-acceptance.json")
    for path in [*(media/name for name in clips),*(root/name for name in required)]:
        if not path.is_file() or path.stat().st_size==0:
            raise RuntimeError("Missing actual acceptance evidence: "+path.name)
    with tempfile.NamedTemporaryFile(mode="w",suffix=".txt",dir=media,delete=False) as handle:
        playlist=Path(handle.name)
        for name in clips:
            handle.write("file '"+name+"'\n")
    try:
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-n",
                        "-f","concat","-safe","1","-i",str(playlist),"-map","0:v:0",
                        "-an","-c:v","libx264","-pix_fmt","yuv420p","-preset","fast",
                        "-crf","24","-movflags","+faststart",str(media/"portfolio-demo.mp4")],
                       check=True,timeout=120)
    finally:
        playlist.unlink()
    entries=[]
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name!="SHA256SUMS":
            with path.open("rb") as handle:
                digest=hashlib.file_digest(handle,"sha256").hexdigest()
            entries.append(digest+"  "+str(path.relative_to(root)))
    (root/"SHA256SUMS").write_text("\n".join(entries)+"\n")
    print("PASS: combined actual browser recordings; checksummed acceptance evidence")


if __name__=="__main__":
    main()
