"""Create responsive WebP variants for the static site.

Original images stay in ``static/assets/images`` as the editable source. Every
site build creates delivery-sized copies in ``dist/assets/images/responsive``.
Keeping this work in one module lets the CLI, desktop UI, validation, and
Cloudflare Pages deployment share the same image workflow.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError as error:  # pragma: no cover - depends on local environment
    raise RuntimeError(
        "缺少圖片處理套件 Pillow。請先執行：python -m pip install -r requirements.txt"
    ) from error


RESPONSIVE_WIDTHS = (480, 800, 1200, 1800)
SUPPORTED_EXTENSIONS = {".avif", ".jpeg", ".jpg", ".png", ".webp"}
WEBP_QUALITY = 82
SAFE_STEM_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass(frozen=True)
class ImageVariant:
    """One generated image candidate."""

    width: int
    height: int
    filename: str
    size_bytes: int


@dataclass(frozen=True)
class ResponsiveImage:
    """Responsive metadata for one source image."""

    source_name: str
    width: int
    height: int
    variants: tuple[ImageVariant, ...]

    def preferred(self, target_width: int = 1200) -> ImageVariant:
        """Return the smallest candidate that meets the requested width."""
        for variant in self.variants:
            if variant.width >= target_width:
                return variant
        return self.variants[-1]


@dataclass(frozen=True)
class ImageBuildReport:
    """Summary shown by CLI and desktop UI after a build."""

    source_count: int
    variant_count: int
    source_bytes: int
    variant_bytes: int


def _candidate_widths(source_width: int) -> list[int]:
    widths = [width for width in RESPONSIVE_WIDTHS if width <= source_width]
    if not widths or (source_width < RESPONSIVE_WIDTHS[-1] and widths[-1] != source_width):
        widths.append(source_width)
    return widths


def _web_image(image: Image.Image) -> Image.Image:
    """Normalize color mode while preserving transparency when present."""
    has_alpha = "A" in image.getbands() or "transparency" in image.info
    return image.convert("RGBA" if has_alpha else "RGB")


def _output_stem(source: Path) -> str:
    """Create a URL-safe, deterministic name for generated candidates."""
    lowered = source.stem.lower()
    if SAFE_STEM_RE.fullmatch(lowered):
        return lowered
    readable = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-") or "image"
    digest = hashlib.sha1(source.name.encode("utf-8")).hexdigest()[:8]
    return f"{readable}-{digest}"


def _generate_one(source: Path, output_dir: Path, output_stem: str, *, fast: bool = False) -> ResponsiveImage:
    try:
        with Image.open(source) as opened:
            if getattr(opened, "is_animated", False) and opened.format not in {"JPEG", "MPO"}:
                raise ValueError("不支援動態圖片，請改用靜態 JPG、PNG、WebP 或 AVIF")
            # Phone cameras may store a normal primary photo plus depth/preview
            # data in an MPO container while keeping a .JPG filename. The first
            # frame is the intended still image for the website.
            if opened.format == "MPO":
                opened.seek(0)
            image = _web_image(ImageOps.exif_transpose(opened))
    except (OSError, ValueError) as error:
        raise ValueError(f"無法處理圖片 {source.name}：{error}") from error

    variants: list[ImageVariant] = []
    for width in _candidate_widths(image.width):
        height = max(1, round(image.height * width / image.width))
        resized = image if width == image.width else image.resize(
            (width, height), Image.Resampling.LANCZOS, reducing_gap=2.0 if fast else None
        )
        filename = f"{output_stem}-{width}w.webp"
        target = output_dir / filename
        resized.save(target, "WEBP", quality=WEBP_QUALITY, method=1 if fast else 6)
        variants.append(
            ImageVariant(
                width=width,
                height=height,
                filename=filename,
                size_bytes=target.stat().st_size,
            )
        )

    return ResponsiveImage(
        source_name=source.name,
        width=image.width,
        height=image.height,
        variants=tuple(variants),
    )


def build_responsive_images(
    source_dir: Path,
    output_dir: Path,
    *,
    cache_dir: Path | None = None,
    cloud_build: bool = False,
    actions_cache: Path | None = None,
    progress=None,
) -> tuple[dict[str, ResponsiveImage], ImageBuildReport]:
    """Generate responsive variants for every supported source image."""
    output_dir.mkdir(parents=True, exist_ok=True)
    sources = sorted(
        path for path in source_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )

    catalog: dict[str, ResponsiveImage] = {}
    used_stems: set[str] = set()
    jobs = []
    for source in sources:
        stem = _output_stem(source)
        if stem in used_stems:
            suffix = hashlib.sha1(source.name.encode("utf-8")).hexdigest()[:8]
            stem = f"{stem}-{suffix}"
        used_stems.add(stem)
        jobs.append((source, stem))

    if cloud_build:
        # GitHub Actions 使用專用快取，Cloudflare 直接建置時仍可無快取執行。
        def generate(job):
            source, stem = job
            return _cached_image(source, output_dir, stem, actions_cache, fast=True)

        print(f"開始處理 {len(jobs)} 張圖片", flush=True)
        reused = 0
        active = set()
        with ThreadPoolExecutor(max_workers=2) as pool:
            for index, (asset, hit, bucket) in enumerate(pool.map(generate, jobs), start=1):
                catalog[asset.source_name] = asset
                reused += int(hit)
                active.add(bucket)
                if index % 25 == 0 or index == len(jobs):
                    print(f"圖片完成 {index}/{len(jobs)}，沿用 {reused}，轉檔 {index - reused}", flush=True)
        # 僅清理 Actions 專用目錄內已刪除或替換的圖片，避免快取越存越大。
        if actions_cache and actions_cache.is_dir():
            for bucket in actions_cache.iterdir():
                if bucket not in active and re.fullmatch(r"[0-9a-f]{64}", bucket.name) and bucket.is_dir():
                    shutil.rmtree(bucket)
    else:
        for index, (source, output_stem) in enumerate(jobs, start=1):
            if progress:
                progress(f"圖片 {index}/{len(sources)}：{source.name}")
            catalog[source.name] = _cached_image(source, output_dir, output_stem, cache_dir)[0]

    report = ImageBuildReport(
        source_count=len(sources),
        variant_count=sum(len(asset.variants) for asset in catalog.values()),
        source_bytes=sum(source.stat().st_size for source in sources),
        variant_bytes=sum(
            variant.size_bytes
            for asset in catalog.values()
            for variant in asset.variants
        ),
    )
    return catalog, report


def _cached_image(
    source: Path, output_dir: Path, output_stem: str, cache_dir: Path | None, *, fast: bool = False
) -> tuple[ResponsiveImage, bool, Path | None]:
    """回傳圖片資料、是否沿用快取及本次使用的快取目錄。"""
    if cache_dir is None:
        return _generate_one(source, output_dir, output_stem, fast=fast), False, None
    version = "fast-v1" if fast else "v1"
    digest = hashlib.sha256(f"{version}:{output_stem}:{RESPONSIVE_WIDTHS}:{WEBP_QUALITY}".encode())
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    bucket = cache_dir / digest.hexdigest()
    manifest = bucket / "metadata.json"
    asset = None
    try:
        metadata = json.loads(manifest.read_text(encoding="utf-8"))
        variants = tuple(ImageVariant(**item) for item in metadata["variants"])
        if variants and all((bucket / v.filename).is_file() and (bucket / v.filename).stat().st_size == v.size_bytes for v in variants):
            asset = ResponsiveImage(source.name, metadata["width"], metadata["height"], variants)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    hit = asset is not None
    if not hit:
        bucket.mkdir(parents=True, exist_ok=True)
        asset = _generate_one(source, bucket, output_stem, fast=fast)
        manifest.write_text(json.dumps(asdict(asset)), encoding="utf-8")
    for variant in asset.variants:
        shutil.copy2(bucket / variant.filename, output_dir / variant.filename)
    return asset, hit, bucket
