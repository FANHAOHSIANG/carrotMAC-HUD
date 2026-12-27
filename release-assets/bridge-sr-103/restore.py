"""Restore the signed package using identical compressed entries from wide.100."""
import gzip, struct
with gzip.open("apk.delta.gz", "rb") as delta, open("wide100.apk", "rb") as old, open("Carrot-Bridge-wide103-SR-TW.apk", "wb") as out:
    while True:
        header = delta.read(12)
        if not header:
            break
        size, offset, count = struct.unpack("<III", header)
        out.write(delta.read(size))
        old.seek(offset)
        out.write(old.read(count))
