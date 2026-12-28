"""Build the two r1 archives using fixed paths, dates, permissions and compression."""
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PART_BYTES = 384 * 1024 ** 2
DEFAULT = (2026, 12, 28, 22, 31, 38)
FILES = [
    (ROOT / "NOTICE.txt", "NOTICE.txt", (2026, 12, 28, 22, 36, 12), 6),
    (ROOT / "jetlink.json", "jetlink.json", DEFAULT, 6),
    *((ROOT / "licenses" / name, "licenses/" + name, DEFAULT, 6)
      for name in ["OpenMDW-1.1.txt", "tinygrad-LICENSE.txt", "SUNNYPILOT-LICENSE.md"]),
    (HERE / "Assemble.command", "Assemble.command", (2026, 12, 28, 22, 38, 0), 6),
    (HERE / "Restore-R3.command", "Restore-R3.command", (2026, 12, 28, 22, 41, 18), 1),
    (None, "R3-layout.json", (2026, 12, 28, 22, 40, 52), 1),
    (HERE / "ReadMe.txt", "ReadMe.txt", (2026, 12, 28, 22, 41, 18), 1),
]


def package(models, out):
    out.mkdir(exist_ok=True)
    with (models / "Lat2V3-JetLink.onnx").open("rb") as src:
        for part, level in [(1, 6), (2, 1)]:
            name = out / f"Lat2V3-Mac-{part}.zip"
            prefix = "Lat2V3-Mac-1/" if part == 1 else ""
            with zipfile.ZipFile(name, "x", zipfile.ZIP_DEFLATED, compresslevel=level) as z:
                with z.open(prefix + f"Lat2V3.part{part}", "w") as dst:
                    while part == 2 or src.tell() < PART_BYTES:
                        chunk = src.read(1024 ** 2)
                        if not chunk:
                            break
                        dst.write(chunk)
                if part == 1:
                    for path, entry, date, compression in FILES:
                        info = zipfile.ZipInfo(prefix + entry, date)
                        info.external_attr = (0o100755 if entry.endswith(".command") else 0o100644) << 16
                        z.writestr(info, (path or models / entry).read_bytes(),
                                   compress_type=zipfile.ZIP_DEFLATED, compresslevel=compression)
            print(name, name.stat().st_size, flush=True)


if __name__ == "__main__":
    package(Path(sys.argv[1]), Path(sys.argv[2]))
