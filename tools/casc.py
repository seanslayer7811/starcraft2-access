"""Read StarCraft II's local CASC archive (SC2Data) without CascLib.

Only the game's files on disk are read; the game process is never touched.

SC2 keeps its file names in an MNDX root table, which this tool does not
parse. Instead it decodes every stored blob and keeps the ones whose content
is interesting (UI layouts, string tables), named by what is inside them.

    python tools/casc.py scan            # list every blob with a content guess -> data/casc/index.json
    python tools/casc.py dump            # write the UI layouts and string tables to data/casc/
    python tools/casc.py grep TEXT       # which dumped files contain TEXT

Storage format (CASC local, idx v7):
  data/BBVVVVVVVV.idx: bucket BB, version V (newest wins). After a 0x20 byte
  header and an 8 byte block header come 18 byte entries: 9 bytes of encoding
  key, 5 bytes big-endian (archive number << 30 | offset), 4 bytes size.
  data/data.NNN at offset: 0x1E byte header, then a BLTE blob.
  BLTE: 'BLTE', u32 BE header size; 0 means one chunk, else 0x0F, u24 chunk
  count and per chunk u32 BE compressed size, u32 BE size, 16 byte MD5.
  Each chunk starts with a mode byte: N raw, Z zlib.
"""
import json
import os
import re
import struct
import sys
import zlib

GAME = r"C:\Program Files (x86)\StarCraft II"
DATA = os.path.join(GAME, "SC2Data", "data")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "casc")


def idx_files():
    newest = {}
    for name in os.listdir(DATA):
        if name.endswith(".idx") and len(name) == 14:
            bucket, version = int(name[:2], 16), int(name[2:10], 16)
            if bucket not in newest or version > newest[bucket][0]:
                newest[bucket] = (version, name)
    return [os.path.join(DATA, n) for _, n in sorted(newest.values())]


def entries():
    """(ekey hex, archive, offset, size) for every stored blob."""
    seen = set()
    for path in idx_files():
        with open(path, "rb") as f:
            raw = f.read()
        size, = struct.unpack_from("<I", raw, 0x20)
        pos = 0x28
        end = min(len(raw), pos + size)
        while pos + 18 <= end:
            key = raw[pos:pos + 9]
            hi, lo = struct.unpack_from(">BI", raw, pos + 9)
            length, = struct.unpack_from("<I", raw, pos + 14)
            pos += 18
            packed = (hi << 32) | lo
            archive, offset = packed >> 30, packed & 0x3FFFFFFF
            if key in seen or length == 0:
                continue
            seen.add(key)
            yield key.hex(), archive, offset, length


_handles = {}


def _data(archive):
    f = _handles.get(archive)
    if f is None:
        f = _handles[archive] = open(os.path.join(DATA, f"data.{archive:03d}"), "rb")
    return f


def read_blob(archive, offset, length, first_chunk_only=False):
    f = _data(archive)
    f.seek(offset + 0x1E)
    blte = f.read(length - 0x1E)
    if blte[:4] != b"BLTE":
        raise ValueError("not BLTE")
    header_size, = struct.unpack_from(">I", blte, 4)
    if header_size == 0:
        chunks = [(len(blte) - 8, None)]
        pos = 8
    else:
        count = int.from_bytes(blte[9:12], "big")
        chunks = []
        for n in range(count):
            comp, plain = struct.unpack_from(">II", blte, 12 + n * 24)
            chunks.append((comp, plain))
        pos = header_size
    out = []
    for comp, _ in chunks:
        chunk = blte[pos:pos + comp]
        pos += comp
        mode = chunk[:1]
        if mode == b"N":
            out.append(chunk[1:])
        elif mode == b"Z":
            out.append(zlib.decompress(chunk[1:]))
        else:
            raise ValueError(f"chunk mode {mode!r}")
        if first_chunk_only:
            break
    return b"".join(out)


def guess(head):
    """What kind of file a blob is, from its first bytes."""
    h = head.lstrip(b"\xef\xbb\xbf")[:4096]
    if h.startswith(b"<?xml") or h.startswith(b"<"):
        if b"<Desc" in h:
            return "layout"
        m = re.search(rb"<(\w+)", h[5:] if h.startswith(b"<?xml") else h)
        return "xml:" + (m.group(1).decode("ascii", "replace") if m else "?")
    if re.match(rb"[\w/#\-\.]+=", h):
        return "strings"
    if h[:4] in (b"DDS ", b"\x89PNG", b"OggS", b"RIFF", b"MPQ\x1a", b"MPQ\x1b"):
        return h[:4].decode("latin1").strip()
    return "other"


def scan():
    os.makedirs(OUT, exist_ok=True)
    found = []
    errors = 0
    for n, (key, archive, offset, length) in enumerate(entries()):
        try:
            kind = guess(read_blob(archive, offset, length, first_chunk_only=True))
        except Exception:
            kind = "error"
            errors += 1
        found.append({"key": key, "a": archive, "o": offset, "n": length, "kind": kind})
        if n % 20000 == 0:
            print(n, flush=True)
    with open(os.path.join(OUT, "index.json"), "w") as f:
        json.dump(found, f)
    counts = {}
    for e in found:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    print(f"{len(found)} blobs, {errors} errors")
    for kind, c in sorted(counts.items(), key=lambda kv: -kv[1])[:40]:
        print(f"  {c:7d} {kind}")


def dump():
    with open(os.path.join(OUT, "index.json")) as f:
        found = json.load(f)
    want = [e for e in found
            if e["kind"] in ("layout", "strings", "xml:StyleFile", "xml:Style", "xml:Includes")]
    for sub in ("layout", "strings", "xml"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)
    for e in want:
        data = read_blob(e["a"], e["o"], e["n"])
        sub = e["kind"].split(":")[0]
        name = e["key"]
        if sub == "xml":
            name = e["kind"][4:] + "_" + name
        with open(os.path.join(OUT, sub, name + ".txt"), "wb") as f:
            f.write(data)
    print(f"wrote {len(want)} files to {OUT}")


def grep(text):
    needle = text.encode("utf-8").lower()
    for sub in ("layout", "strings", "xml"):
        folder = os.path.join(OUT, sub)
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), "rb") as f:
                if needle in f.read().lower():
                    print(os.path.join(sub, name))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if cmd == "scan":
        scan()
    elif cmd == "dump":
        dump()
    elif cmd == "grep":
        grep(" ".join(sys.argv[2:]))
