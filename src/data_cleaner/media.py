from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path


SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
SAFE_ASSET_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class ImageAsset:
    label: str
    relative_path: str


def image_asset_blocks(image_assets: list[ImageAsset]) -> list[str]:
    return [f"![{asset.label}]({asset.relative_path})" for asset in image_assets]


def extract_zip_image_assets(
    input_path: Path,
    archive_prefix: str,
    output_dir: Path,
    relative_dir: str,
    filename_prefix: str,
) -> list[ImageAsset]:
    output_dir.mkdir(parents=True, exist_ok=True)
    image_assets: list[ImageAsset] = []
    with zipfile.ZipFile(input_path) as archive:
        media_names = [
            name
            for name in sorted(archive.namelist())
            if name.startswith(archive_prefix)
            and not name.endswith("/")
            and Path(name).suffix.lower() in SUPPORTED_IMAGE_SUFFIXES
        ]
        for index, name in enumerate(media_names, start=1):
            suffix = Path(name).suffix.lower()
            filename = f"{safe_asset_name(filename_prefix)}-image-{index:03d}{suffix}"
            target_path = output_dir / filename
            target_path.write_bytes(archive.read(name))
            image_assets.append(ImageAsset(label=f"原图 {index}", relative_path=f"{relative_dir}/{filename}"))
    return image_assets


def safe_asset_name(name: str) -> str:
    cleaned = SAFE_ASSET_RE.sub("-", Path(name).stem).strip("-._")
    return cleaned or "file"
