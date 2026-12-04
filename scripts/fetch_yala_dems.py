"""Download the three Yala Glacier elevation maps (DEMs) that HimSim needs: about 24 MB.

    python scripts/fetch_yala_dems.py                  # into DEM_and_ortho/DEM_and_ortho/ (or $HIMSIM_DATA)
    python scripts/fetch_yala_dems.py --dest D:/yala   # somewhere else (then set HIMSIM_DATA to that folder)

The maps are published by Sunako, Fujita, Izumi, Yamaguchi, Sakai & Kayastha (2023), Journal of Glaciology 69(274),
425-432, doi:10.1017/jog.2022.118, as one 1.6 GB zip on Zenodo (doi:10.5281/zenodo.7412758, CC BY 4.0: free to use,
with credit). Almost all of that zip is a 7 cm aerial photo the model never reads, so this script asks Zenodo for only
the bytes of the three DEM files inside it (HTTP range requests) instead of downloading the whole zip. If the server
won't send parts of the file, it falls back to downloading the whole zip once (``--whole-zip`` forces that).

Every file is checked: zip's own checksum (CRC-32) and the exact size. Existing files with the right size are kept.
Standard library only, so it runs as soon as Python is installed.
"""

from __future__ import annotations

import argparse
import http.client
import io
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://zenodo.org/records/7412758/files/DEM_and_ortho.zip?download=1"
# name inside the zip -> size in bytes (from the Zenodo zip, checked 4 Dec 2026). Same names as himsim.glacier.sites.YALA.
FILES = {
    "1981Yala_dem_20_-10_bias_cor.tif": 165_413,
    "2007Yala_dem_0_-4_bias_cor.tif": 28_594_106,
    "2015Yala_dem_0_0_bias_cor.tif": 10_393_498,
}
HEADERS = {"User-Agent": "HimSim-data-fetch (https://github.com/Binamraaa/HimSim)"}
CREDIT = ("Yala DEMs: Sunako, S., Fujita, K., Izumi, T., Yamaguchi, S., Sakai, A. and Kayastha, R. B. (2023), "
          "J. Glaciol. 69(274), 425-432, doi:10.1017/jog.2022.118; data doi:10.5281/zenodo.7412758 (CC BY 4.0).")


# home and school networks drop now and then: these errors are worth another try
NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError)


def retry(action, tries: int = 6):
    """Run ``action()``; on a network error wait a little and run it again."""
    for attempt in range(tries):
        try:
            return action()
        except NETWORK_ERRORS as err:
            if attempt == tries - 1:
                raise
            wait = 5 * (attempt + 1)
            print(f"  network problem ({type(err).__name__}); trying again in {wait} s...")
            time.sleep(wait)


def open_url(url: str, headers: dict | None = None, method: str = "GET"):
    req = urllib.request.Request(url, headers={**HEADERS, **(headers or {})}, method=method)
    return retry(lambda: urllib.request.urlopen(req, timeout=120))


class NoPartialDownloads(Exception):
    """The server sent the whole file when asked for a part of it."""


class RemoteFile(io.RawIOBase):
    """A read-only file on a web server, read in pieces with HTTP range requests, so ``zipfile`` can open it."""

    BLOCK = 4 << 20  # ask for at least 4 MB at a time

    def __init__(self, url: str):
        super().__init__()
        self.url = url
        with open_url(url, method="HEAD") as r:
            self.size = int(r.headers["Content-Length"])
        self.pos = 0
        self.buf_start, self.buf = 0, b""
        self.received = 0

    def _get(self, first: int, last: int) -> bytes:
        """Bytes first..last of the file, in one request (retried as a whole if the connection drops)."""
        req = urllib.request.Request(self.url, headers={**HEADERS, "Range": f"bytes={first}-{last}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            if r.status != 206:
                raise NoPartialDownloads()
            data = r.read()
        if len(data) != last - first + 1:
            raise http.client.IncompleteRead(data, last - first + 1 - len(data))
        return data

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=os.SEEK_SET):
        self.pos = {os.SEEK_SET: 0, os.SEEK_CUR: self.pos, os.SEEK_END: self.size}[whence] + offset
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        end = self.pos + n
        if not (self.buf_start <= self.pos and end <= self.buf_start + len(self.buf)):
            last = min(self.size, self.pos + max(n, self.BLOCK)) - 1
            self.buf_start, self.buf = self.pos, retry(lambda: self._get(self.pos, last))
            self.received += len(self.buf)
        out = self.buf[self.pos - self.buf_start:end - self.buf_start]
        self.pos += len(out)
        return out


def extract(zf: zipfile.ZipFile, names: list[str], dest: Path) -> None:
    members = {Path(i.filename).name: i for i in zf.infolist()}
    for name in names:
        info = members.get(name)
        if info is None:
            sys.exit(f"{name} is not in the Zenodo zip any more. Please report this at "
                     "https://github.com/Binamraaa/HimSim/issues")
        print(f"  {name}: {info.compress_size / 1e6:.1f} MB to download")
        tmp = dest / (name + ".part")
        with zf.open(info) as src, open(tmp, "wb") as out:  # zipfile checks the CRC-32 as it reads
            shutil.copyfileobj(src, out, 1 << 20)
        if tmp.stat().st_size != FILES[name]:
            tmp.unlink()
            sys.exit(f"{name} has the wrong size after download. Please run the script again.")
        tmp.replace(dest / name)


def main() -> None:
    default = Path(os.environ.get("HIMSIM_DATA", ROOT / "DEM_and_ortho" / "DEM_and_ortho"))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dest", type=Path, default=default, help=f"folder for the DEMs (default: {default})")
    ap.add_argument("--whole-zip", action="store_true", help="download the whole 1.6 GB zip instead of parts of it")
    args = ap.parse_args()

    dest = args.dest.expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)
    todo = [n for n, size in FILES.items() if not ((dest / n).is_file() and (dest / n).stat().st_size == size)]
    print(f"Yala Glacier DEMs -> {dest}")
    if not todo:
        print("  all three are already there.")
    elif not args.whole_zip:
        try:
            remote = RemoteFile(URL)
            with zipfile.ZipFile(remote) as zf:  # RemoteFile asks for 4 MB per request itself
                extract(zf, todo, dest)
            print(f"  done ({remote.received / 1e6:.1f} MB downloaded).")
        except NoPartialDownloads:
            args.whole_zip = True
            print("  Zenodo would not send parts of the zip, so downloading all of it (1.6 GB) instead.")
    if todo and args.whole_zip:
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            path = Path(tmp) / "DEM_and_ortho.zip"
            with open_url(URL) as r, open(path, "wb") as f:
                total = int(r.headers.get("Content-Length", 0))
                got = 0
                while chunk := r.read(8 << 20):
                    f.write(chunk)
                    got += len(chunk)
                    print(f"\r  downloading the zip: {got / 1e6:,.0f} / {total / 1e6:,.0f} MB", end="", flush=True)
            print()
            with zipfile.ZipFile(path) as zf:
                extract(zf, todo, dest)

    print(f"\n{CREDIT}")
    if dest != (ROOT / "DEM_and_ortho" / "DEM_and_ortho").resolve() and os.environ.get("HIMSIM_DATA") != str(dest):
        print(f"\nHimSim looks in DEM_and_ortho/DEM_and_ortho/ by default. Tell it about this folder first:\n"
              f'  Windows (PowerShell):  $env:HIMSIM_DATA = "{dest}"\n'
              f'  macOS / Linux:         export HIMSIM_DATA="{dest}"')
    print("\nNext: python -m web    (then open http://127.0.0.1:8600)")


if __name__ == "__main__":
    main()
