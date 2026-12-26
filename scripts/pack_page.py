"""Pack what the demo page runs in the browser: this package, the snapshot and sqlglot, all as the server uses them."""

from importlib.metadata import files
from zipfile import ZIP_DEFLATED, ZipFile

from quake_analyst.warehouse import ROOT, SNAPSHOT

if __name__ == "__main__":
    target = ROOT / "public/python.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in [*sorted((ROOT / "quake_analyst").glob("*.py")), SNAPSHOT]:
            archive.write(path, path.relative_to(ROOT))
        for file in files("sqlglot"):  # the locked version, with its licence
            if file.suffix != ".pyc":
                archive.write(file.locate(), str(file))
    print(f"{target.relative_to(ROOT)} {target.stat().st_size:,} bytes")
