from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[2]
with ZipFile(root / "private-ai-bridge.xpi", "w", ZIP_DEFLATED) as archive:
    for path in sorted((root / "thunderbird").iterdir()):
        if path.is_file():
            archive.write(path, path.name)
print(root / "private-ai-bridge.xpi")
