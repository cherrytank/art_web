"""Build the static site, including responsive delivery images."""

from __future__ import annotations

import html
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from image_pipeline import ImageBuildReport, ResponsiveImage, build_responsive_images
from content_format import plain_summary, render_blocks
from project_paths import get_project_root


ROOT = get_project_root()
CONTENT = ROOT / "content"
TEMPLATES = ROOT / "templates"
DIST = ROOT / "dist"
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAV_KEYS = ("home", "about", "works", "exhibitions", "classes", "writings", "contact")
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
IMAGE_SOURCE = ROOT / "static" / "assets" / "images"
RESPONSIVE_OUTPUT = DIST / "assets" / "images" / "responsive"
IMAGE_CATALOG: dict[str, ResponsiveImage] = {}
HERO_IMAGE_SIZES = "(max-width: 760px) 100vw, 56vw"
CARD_IMAGE_SIZES = "(max-width: 760px) 100vw, 50vw"
DETAIL_IMAGE_SIZES = "(max-width: 760px) 100vw, 55vw"
ARTICLE_THUMB_SIZES = "(max-width: 760px) 100vw, 180px"


@dataclass(frozen=True)
class BuildReport:
    page_count: int
    images: ImageBuildReport


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def display_title(record: dict[str, Any]) -> str:
    """Optional editorial line breaks; never allow content to inject HTML."""
    lines = record.get("title_lines") or [record["title"]]
    return "<br>".join(escape(line) for line in lines)


def collection_label(work: dict[str, Any]) -> str:
    """Publish status only, including search text; collector names stay private."""
    return "已收藏" if work.get("collection") else ""


def sort_works(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """年份由新到舊，同年編號依數值由小到大，無編號排在同年最後。"""
    def key(work: dict[str, Any]) -> tuple:
        number = str(work.get("catalog_number") or "").strip()
        year = str(work.get("year", ""))
        return (-(int(year) if year.isdecimal() else 0), not number.isdecimal(),
                int(number) if number.isdecimal() else 0, str(work.get("slug", "")))
    return sorted(works, key=key)


def page_image(slot: str, root: str, sizes: str, **options: Any) -> str:
    """Render an editable page image through the shared responsive pipeline."""
    data = load_json(CONTENT / "page_images.json")[slot]
    return responsive_image(data["image"], data["alt"], root, sizes, **options)


def responsive_image(
    filename: str,
    alt: str,
    root: str,
    sizes: str,
    *,
    css_class: str = "",
    priority: bool = False,
    lightbox: bool = False,
) -> str:
    """Render an image that lets each device choose an appropriate width."""
    try:
        asset = IMAGE_CATALOG[filename]
    except KeyError as error:
        raise ValueError(f"圖片尚未納入最佳化流程：{filename}") from error

    image_root = f"{root}assets/images/responsive/"
    fallback = asset.preferred(1200)
    srcset = ", ".join(
        f"{image_root}{variant.filename} {variant.width}w"
        for variant in asset.variants
    )
    attributes = [
        f'src="{image_root}{fallback.filename}"',
        f'srcset="{srcset}"',
        f'sizes="{escape(sizes)}"',
        f'width="{asset.width}"',
        f'height="{asset.height}"',
        f'alt="{escape(alt)}"',
        'decoding="async"',
        'loading="eager"' if priority else 'loading="lazy"',
    ]
    if css_class:
        attributes.append(f'class="{escape(css_class)}"')
    if priority:
        attributes.append('fetchpriority="high"')
    if lightbox:
        enlarged = asset.preferred(1800)
        lightbox_label = escape(f"放大圖片：{alt}")
        attributes.extend(
            [
                f'data-lightbox-src="{image_root}{enlarged.filename}"',
                'tabindex="0"',
                'role="button"',
                'aria-haspopup="dialog"',
                'aria-controls="image-lightbox"',
                f'aria-label="{lightbox_label}"',
            ]
        )
    return "<img " + " ".join(attributes) + ">"


def social_image_path(filename: str) -> str:
    """Return a compressed 1200px-class asset for social metadata."""
    try:
        asset = IMAGE_CATALOG[filename]
    except KeyError as error:
        raise ValueError(f"找不到社群分享圖片：{filename}") from error
    return f"responsive/{asset.preferred(1200).filename}"


def render(template: str, **values: object) -> str:
    """Replace small, explicit ``{{name}}`` slots in a trusted template."""
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", str(value))
    unresolved = sorted(set(re.findall(r"{{([a-z_]+)}}", template)))
    if unresolved:
        raise ValueError(f"Unresolved template values: {', '.join(unresolved)}")
    return template


def load_records(folder: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted((CONTENT / folder).glob("*.json")):
        record = load_json(path)
        slug = record.get("slug", "")
        if not SLUG_RE.fullmatch(slug):
            raise ValueError(f"Invalid slug in {path}: {slug!r}")
        if path.stem != slug:
            raise ValueError(f"Filename and slug differ: {path.name} / {slug}")
        records.append(record)
    return records


def current_exhibition_url(root: str) -> str:
    """導向第一個有詳細頁的當期展覽；從缺時回到展覽資訊。"""
    detail_slugs = {item["slug"] for item in load_records("exhibition_details")}
    for item in load_json(CONTENT / "exhibitions.json"):
        slug = item.get("slug")
        if item.get("current") and slug in detail_slugs:
            return f"{root}exhibitions/{slug}/index.html"
    return f"{root}exhibitions/index.html"


def write_page(
    output: str,
    *,
    title: str,
    description: str,
    main: str,
    root: str,
    active: str,
    body_class: str,
    social_image: str = "og.png",
) -> None:
    base = read_text(TEMPLATES / "base.html")
    active_values = {
        f"{key}_active": 'aria-current="page"' if key == active else ""
        for key in NAV_KEYS
    }
    social_tags = [
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{escape(title)}">',
        f'<meta property="og:description" content="{escape(description)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{escape(title)}">',
        f'<meta name="twitter:description" content="{escape(description)}">',
    ]
    if SITE_URL:
        page_path = output.removesuffix("index.html")
        page_url = f"{SITE_URL}/{page_path}".rstrip("/") + "/"
        image_url = f"{SITE_URL}/assets/images/{social_image_path(social_image)}"
        social_tags.extend(
            [
                f'<link rel="canonical" href="{escape(page_url)}">',
                f'<meta property="og:url" content="{escape(page_url)}">',
                f'<meta property="og:image" content="{escape(image_url)}">',
                f'<meta name="twitter:image" content="{escape(image_url)}">',
            ]
        )
    document = render(
        base,
        title=escape(title),
        description=escape(description),
        root=root,
        current_exhibition_url=escape(current_exhibition_url(root)),
        css_version=hashlib.sha256((ROOT / "static/css/styles.css").read_bytes()).hexdigest()[:16],
        js_version=hashlib.sha256((ROOT / "static/js/site.js").read_bytes()).hexdigest()[:16],
        update_version=hashlib.sha256((ROOT / "static/js/update-check.js").read_bytes()).hexdigest()[:16],
        body_class=body_class,
        main=main,
        year=date.today().year,
        social_meta="\n  ".join(social_tags),
        **active_values,
    )
    target = DIST / output
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")


def build_home(site: dict[str, Any]) -> None:
    main = render(
        read_text(TEMPLATES / "home.html"),
        intro=escape(site["home_intro"]),
        intro_en=escape(site["home_intro_en"]),
        portrait_caption=escape(site["portrait_caption"]),
        home_image=page_image(
            "home",
            "",
            HERO_IMAGE_SIZES,
            priority=True,
        ),
        home_signature=page_image(
            "home_signature",
            "",
            "190px",
            css_class="home-signature",
        ),
    )
    write_page(
        "index.html",
        title=f"{site['name_zh']}｜{site['role_zh']}",
        description=site["tagline_zh"],
        main=main,
        root="",
        active="home",
        body_class="page-home",
    )


def build_about(site: dict[str, Any]) -> None:
    data = load_json(CONTENT / "about.json")
    education = "".join(
        f'<div class="timeline-item"><time>{escape(item["year"])}</time>'
        f'<p>{escape(item["zh"])}<small>{escape(item["en"])}</small></p></div>'
        for item in data["education"]
    )
    positions = "".join(
        f'<p><time>{escape(item["period"])}</time><span>{escape(item["title"])}</span></p>'
        for item in data["positions"]
    )
    current_data = data["current"]
    if isinstance(current_data, list):
        current = "".join(
            f'<p>{escape(item["zh"])}<small>{escape(item.get("en", ""))}</small></p>'
            for item in current_data
        )
    else:
        current = f"<p>{escape(current_data)}</p>"
    main = render(
        read_text(TEMPLATES / "about.html"),
        root="../",
        education_url="index.html",
        philosophy_url="philosophy/index.html",
        portrait_image=page_image(
            "about",
            "../",
            DETAIL_IMAGE_SIZES,
            priority=True,
        ),
        intro_zh=escape(data["intro_zh"]),
        intro_en=escape(data["intro_en"]),
        philosophy=escape(data["philosophy"]),
        education=education,
        positions=positions,
        current=current,
    )
    write_page(
        "about/index.html",
        title=f"關於｜{site['name_zh']}",
        description=data["intro_zh"],
        main=main,
        root="../",
        active="about",
        body_class="page-about",
    )

    statement = render(
        read_text(TEMPLATES / "philosophy.html"),
        education_url="../index.html",
        philosophy_url="index.html",
        portrait_image=page_image(
            "philosophy",
            "../../",
            DETAIL_IMAGE_SIZES,
            priority=True,
        ),
        intro_zh=escape(data.get("philosophy_intro_zh", data["intro_zh"])),
        intro_en=escape(data.get("philosophy_intro_en", data["intro_en"])),
        philosophy=escape(data["philosophy"]),
    )
    write_page(
        "about/philosophy/index.html",
        title=f"創作理念｜{site['name_zh']}",
        description=data["philosophy"],
        main=statement,
        root="../../",
        active="about",
        body_class="page-about page-philosophy",
    )


def build_chronology(site: dict[str, Any]) -> None:
    data = load_json(CONTENT / "chronology.json")
    entries = []
    for entry in sorted(data["entries"], key=lambda item: int(item["year"]), reverse=True):
        if not entry["events"]:
            continue
        events = "".join(f'<li>{escape(event)}</li>' for event in entry["events"])
        entries.append(f'<section class="chronology-year"><h2>{escape(entry["year"])}</h2><ul>{events}</ul></section>')
    main = render(read_text(TEMPLATES / "chronology.html"),
                  intro_zh=escape(data["intro_zh"]), intro_en=escape(data["intro_en"]),
                  entries="".join(entries))
    write_page("about/chronology/index.html", title=f"年表．大事記｜{site['name_zh']}",
               description=data["intro_zh"], main=main, root="../../",
               active="about", body_class="page-about page-chronology")


def work_card(work: dict[str, Any], root: str, *, enlarge: bool = False) -> str:
    search = " ".join(
        str(work.get(key, ""))
        for key in (
            "catalog_number",
            "title_zh",
            "title_en",
            "year",
            "medium_zh",
            "dimensions",
        )
    ).lower() + " " + collection_label(work)
    title_en = (
        f'<p class="work-title-en">{escape(work["title_en"])}</p>'
        if work.get("title_en")
        else ""
    )
    collection = (
        f'<p class="work-collection">{collection_label(work)}</p>'
        if work.get("collection")
        else ""
    )
    detail_link = f'{root}works/{escape(work["slug"])}/index.html'
    image = responsive_image(work["image"], work["alt"], root, CARD_IMAGE_SIZES, lightbox=enlarge)
    image_start = "" if enlarge else f'<a href="{detail_link}">'
    title_start = f'<a href="{detail_link}">' if enlarge else ""
    return (
        f'<article id="{escape(work["slug"])}" class="work-card" data-year="{escape(work["year"])}" '
        f'data-search="{escape(search)}">{image_start}'
        f'<div class="work-image">{image}</div>{title_start}'
        '<div class="work-meta"><div class="work-primary">'
        f'<h2><span class="work-number">{escape(work.get("catalog_number", ""))}</span>'
        f'<span class="work-title">{escape(work["title_zh"])}</span></h2>'
        f'<time datetime="{escape(work["year"])}">{escape(work["year"])}</time></div>'
        f'{title_en}<p class="work-dimensions">{escape(work["dimensions"])}</p>'
        f'{collection}</div></a></article>'
    )


def work_gallery(work: dict[str, Any], root: str) -> str:
    """Render one artwork image or a swipeable set of supplied detail images."""
    images = [work["image"], *work.get("gallery", [])]
    if len(images) == 1:
        return (
            '<figure class="work-gallery-single">'
            + responsive_image(
                images[0],
                work["alt"],
                root,
                DETAIL_IMAGE_SIZES,
                priority=True,
                lightbox=True,
            )
            + "</figure>"
        )

    slides: list[str] = []
    for index, filename in enumerate(images):
        alt = work["alt"] if index == 0 else f'{work["alt"]}局部 {index}'
        slides.append(
            '<figure class="gallery-slide">'
            + responsive_image(
                filename,
                alt,
                root,
                DETAIL_IMAGE_SIZES,
                priority=index == 0,
                lightbox=True,
            )
            + "</figure>"
        )
    count = len(images)
    return (
        f'<section class="work-gallery" data-gallery aria-label="{escape(work["title_zh"])}作品圖庫">'
        f'<div class="gallery-track" data-gallery-track>{"".join(slides)}</div>'
        '<div class="gallery-controls">'
        '<button type="button" data-gallery-prev aria-label="上一張作品圖片">←</button>'
        f'<p aria-live="polite"><span data-gallery-current>1</span> / {count}</p>'
        '<button type="button" data-gallery-next aria-label="下一張作品圖片">→</button>'
        "</div></section>"
    )


def build_works(site: dict[str, Any], works: list[dict[str, Any]]) -> None:
    works = sort_works(works)
    years = sorted({str(work["year"]) for work in works}, reverse=True)
    year_options = "".join(f'<option value="{escape(year)}">{escape(year)}</option>' for year in years)
    main = render(
        read_text(TEMPLATES / "works-index.html"),
        root="../",
        intro=escape(load_json(CONTENT / "page_copy.json")["works_intro"]),
        hero_image=page_image(
            "works",
            "../",
            HERO_IMAGE_SIZES,
            priority=True,
            lightbox=True,
        ),
        year_options=year_options,
        work_count=len(works),
        works="".join(work_card(work, "../") for work in works),
    )
    write_page(
        "works/index.html",
        title=f"作品｜{site['name_zh']}",
        description="沈東榮油畫作品選集：自然風景、花卉與靜物。",
        main=main,
        root="../",
        active="works",
        body_class="page-works",
    )

    detail_template = read_text(TEMPLATES / "work-detail.html")
    for work in works:
        collection_row = ""
        if work.get("collection"):
            collection_row = '<div><dt>典藏</dt><dd>已收藏</dd></div>'
        descriptions = work.get("description", [])
        description = render_article_blocks(descriptions)
        title_en_line = (
            f'<p class="detail-title-en">{escape(work["title_en"])}</p>'
            if work.get("title_en")
            else ""
        )
        detail = render(
            detail_template,
            root="../../",
            work_gallery=work_gallery(work, "../../"),
            year=escape(work["year"]),
            title_zh=escape(work["title_zh"]),
            title_en_line=title_en_line,
            catalog_number=escape(work.get("catalog_number", "")),
            slug=escape(work["slug"]),
            medium_zh=escape(work["medium_zh"]),
            medium_en=escape(work["medium_en"]),
            dimensions=escape(work["dimensions"]),
            collection_row=collection_row,
            description_block=(f'<div class="work-body formatted-content">{description}</div>' if description else ""),
        )
        write_page(
            f"works/{work['slug']}/index.html",
            title=f"{work['title_zh']}｜{site['name_zh']}",
            description=(
                plain_summary(descriptions)
                if descriptions
                else f'{work["title_zh"]}，{work["year"]}，{work["dimensions"]}。'
            ),
            main=detail,
            root="../../",
            active="works",
            body_class="page-work-detail",
            social_image=work["image"],
        )


def exhibition_month(item: dict[str, Any]) -> str:
    """優先使用指定月份，舊展覽則從展期起始日取得月份。"""
    month = str(item.get("month") or "").strip()
    if not month:
        match = re.match(r"\s*\d{4}[./年-]\s*(\d{1,2})(?!\d)", item.get("date", ""))
        month = match.group(1) if match else ""
    return month.zfill(2) if re.fullmatch(r"0?[1-9]|1[0-2]", month) else ""


def exhibition_period(item: dict[str, Any]) -> str:
    month = exhibition_month(item)
    return str(item["year"]) + (f".{month}" if month else "")


def exhibition_row(item: dict[str, Any], root: str) -> str:
    title = f"《{escape(item['title'])}》"
    if item.get("slug"):
        title = (
            f'<a href="{root}exhibitions/{escape(item["slug"])}/index.html">'
            f"{title}<span aria-hidden=\"true\">→</span></a>"
        )
    return (
        f'<article class="exhibition-row"><time>{escape(exhibition_period(item))}</time>'
        f"<h3>{title}</h3><p>{escape(item['venue'])}</p>"
        f"<p>{escape(item['city'])}</p></article>"
    )


def current_exhibition_card(
    item: dict[str, Any],
    root: str,
    detail_slugs: set[str],
) -> str:
    """Render a linked current exhibition only when its detail page exists."""
    content = (
        f'<p>{escape(item["year"])}</p><h3>《{escape(item["title"])}》</h3>'
        f'<p>{escape(item["venue"])}・{escape(item["city"])}</p>'
    )
    slug = item.get("slug")
    if slug and slug in detail_slugs:
        return (
            f'<a class="current-exhibition-card" '
            f'href="{root}exhibitions/{escape(slug)}/index.html">{content}</a>'
        )
    return f'<article class="current-exhibition-card">{content}</article>'


def exhibition_page_link(
    item: dict[str, Any] | None,
    root: str,
    direction: str,
) -> str:
    label = "上一個展覽" if direction == "previous" else "下一個展覽"
    english = "Previous Exhibition" if direction == "previous" else "Next Exhibition"
    if item is None:
        return f'<span class="is-disabled"><small>{english}</small>{label}</span>'
    return (
        f'<a href="{root}exhibitions/{escape(item["slug"])}/index.html">'
        f"<small>{english}</small>{label}</a>"
    )


def build_exhibitions(
    site: dict[str, Any],
    works: list[dict[str, Any]],
    details: list[dict[str, Any]],
) -> None:
    items = load_json(CONTENT / "exhibitions.json")
    by_slug = {detail["slug"]: detail for detail in details}
    for item in items:
        if not item.get("month"):
            item["month"] = exhibition_month(by_slug.get(item.get("slug"), {}))
    items.sort(key=exhibition_period, reverse=True)
    rows = "".join(exhibition_row(item, "../") for item in items)
    current_items = [item for item in items if item.get("current")]
    detail_slugs = {detail["slug"] for detail in details}
    current_exhibitions = "".join(
        current_exhibition_card(item, "../", detail_slugs)
        for item in current_items
    )
    if not current_items:
        current_exhibitions = (
            '<article class="current-exhibition-card current-exhibition-empty">'
            '<div class="exhibition-empty-copy"><h3>目前無檔期</h3>'
            '<p lang="en">No Current Exhibition</p></div></article>'
        )
    main = render(
        read_text(TEMPLATES / "exhibitions.html"),
        root="../",
        intro=escape(load_json(CONTENT / "page_copy.json")["exhibitions_intro"]),
        hero_image=page_image(
            "exhibitions",
            "../",
            HERO_IMAGE_SIZES,
            priority=True,
            lightbox=True,
        ),
        current_exhibitions=current_exhibitions,
        exhibitions=rows,
    )
    write_page(
        "exhibitions/index.html",
        title=f"展覽資訊｜{site['name_zh']}",
        description="沈東榮歷年個展、藝術活動與展覽紀錄。",
        main=main,
        root="../",
        active="exhibitions",
        body_class="page-exhibitions",
    )

    work_by_slug = {work["slug"]: work for work in works}
    detail_template = read_text(TEMPLATES / "exhibition-detail.html")
    details = sorted(details, key=exhibition_period, reverse=True)
    for index, detail_data in enumerate(details):
        selected_records: list[dict[str, Any]] = []
        for slug in detail_data.get("selected_work_slugs", []):
            if slug not in work_by_slug:
                raise ValueError(f"展覽引用了不存在的作品：{slug}")
            selected_records.append(work_by_slug[slug])
        selected_works = [work_card(work, "../../", enlarge=True) for work in sort_works(selected_records)]

        gallery = "".join(
            '<figure>'
            + responsive_image(
                filename,
                f'{detail_data["title_zh"]}展場現場照片 {photo_index}',
                "../../",
                "(max-width: 760px) 100vw, 42vw",
                lightbox=True,
            )
            + "</figure>"
            for photo_index, filename in enumerate(detail_data.get("gallery", []), start=1)
        )
        introduction = render_article_blocks(detail_data.get("introduction", []))
        previous_item = details[index - 1] if index > 0 else None
        next_item = details[index + 1] if index + 1 < len(details) else None
        detail = render(
            detail_template,
            root="../../",
            year=escape(detail_data["year"]),
            title_zh=escape(detail_data["title_zh"]),
            title_en=escape(detail_data.get("title_en", "")),
            subtitle=escape(detail_data["subtitle"]),
            artist=escape(detail_data["artist"]),
            date=escape(detail_data["date"]),
            venue=escape(detail_data["venue"]),
            city=escape(detail_data["city"]),
            address=escape(detail_data["address"]),
            opening_hours=escape(detail_data["opening_hours"]),
            cover_image=responsive_image(
                detail_data["cover_image"],
                detail_data["cover_alt"],
                "../../",
                "(max-width: 760px) 100vw, 64vw",
                priority=True,
                lightbox=True,
            ) if detail_data.get("cover_image") else "",
            poster_image=responsive_image(
                detail_data["poster_image"],
                detail_data["poster_alt"],
                "../../",
                "(max-width: 760px) 100vw, 28vw",
                lightbox=True,
            ) if detail_data.get("poster_image") else "",
            introduction=introduction,
            gallery=gallery,
            selected_works="".join(selected_works),
            publication=publication_html(detail_data.get("publication", {})),
            previous_exhibition=exhibition_page_link(previous_item, "../../", "previous"),
            next_exhibition=exhibition_page_link(next_item, "../../", "next"),
        )
        write_page(
            f'exhibitions/{detail_data["slug"]}/index.html',
            title=f'{detail_data["title_zh"]}｜{site["name_zh"]}',
            description=plain_summary(detail_data.get("introduction", [])) or detail_data["title_zh"],
            main=detail,
            root="../../",
            active="exhibitions",
            body_class="page-exhibition-detail",
            social_image=detail_data.get("cover_image") or detail_data.get("poster_image") or "og.png",
        )


def publication_html(data: dict) -> str:
    """Optional exhibition catalogue; an empty title hides the entire section."""
    if not data.get("title", "").strip():
        return ""
    picture = responsive_image(data["image"], data.get("alt") or data["title"], "../../", "400px", lightbox=True) if data.get("image") else ""
    return ('<section class="exhibition-publication page-section"><div class="section-heading">'
            '<p class="section-kicker">Publication</p><h2>出版作品</h2></div>'
            f'<h3>{escape(data["title"])}</h3>{picture}'
            f'<div class="formatted-content">{render_article_blocks(data.get("description", []))}</div></section>')


def build_classes(site: dict[str, Any]) -> None:
    data = load_json(CONTENT / "classes.json")
    schedule = "".join(f"<span>{escape(item)}</span>" for item in data["schedule"])
    features = "".join(
        f'<li>{course_icon(index)}<h3>{escape(item["title"])}</h3><p>{escape(item["text"])}</p></li>'
        for index, item in enumerate(data["features"])
    )
    main = render(
        read_text(TEMPLATES / "classes.html"),
        root="../",
        hero_image=page_image(
            "classes",
            "../",
            "100vw",
            priority=True,
        ),
        course_image=page_image(
            "classes_detail",
            "../",
            DETAIL_IMAGE_SIZES,
        ),
        title=escape(data["title"]),
        intro=escape(data["intro"]),
        course=escape(data["course"]),
        schedule=schedule,
        location=escape(data["location"]),
        features=features,
    )
    write_page(
        "classes/index.html",
        title=f"油畫教學｜{site['name_zh']}",
        description=data["intro"],
        main=main,
        root="../",
        active="classes",
        body_class="page-classes",
    )


def date_display(value: str) -> str:
    # A publication may supply only its year; do not invent a month or day.
    if re.fullmatch(r"[0-9]{4}", value) and 1 <= int(value) <= 9999:
        return value
    return datetime.strptime(value, "%Y-%m-%d").strftime("%Y.%m.%d")


def course_icon(index: int) -> str:
    """Small decorative line icons: observation, palette, time, finished work."""
    paths = (
        '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
        '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-4 2 2 0 0 1 1-4h3a3 3 0 0 0 3-3c0-4-4-7-9-7Z"/><circle cx="7" cy="10" r="1"/><circle cx="11" cy="7" r="1"/><circle cx="16" cy="8" r="1"/>',
        '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
        '<path d="M4 3h16v18H4Z M7 16l4-5 3 3 3-4"/><circle cx="8" cy="7" r="1"/>',
    )
    return '<svg class="feature-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' + paths[index % len(paths)] + '</svg>'


def article_row(article: dict[str, Any], root: str) -> str:
    return (
        f'<article id="{escape(article["slug"])}" class="article-row" data-category="{escape(article["category"])}">'
        f'<time datetime="{escape(article["date"])}">{date_display(article["date"])}</time>'
        f'<div><h2>{escape(article["title"])}</h2><p>{escape(article["category_en"])}・'
        f'{escape(article["category_zh"])}</p></div>'
        f'{responsive_image(article["image"], article["image_alt"], root, ARTICLE_THUMB_SIZES, lightbox=True)}'
        f'<a href="{root}writings/{escape(article["slug"])}/index.html">Read article →</a></article>'
    )


def render_article_blocks(blocks: list[dict[str, str]]) -> str:
    return render_blocks(blocks, image_renderer=inline_content_image)


def inline_content_image(filename: str, caption: str) -> str:
    """只接受已匯入的圖片檔名，並沿用響應式圖片與點擊放大。"""
    if not filename or Path(filename).name != filename or any(char in filename for char in ("/", "\\", ":")):
        raise ValueError("內文圖片須先由管理器匯入，不能使用外部網址或檔案路徑。")
    picture = responsive_image(filename, caption or "內容圖片", "../../", DETAIL_IMAGE_SIZES, lightbox=True)
    label = f"<figcaption>{escape(caption)}</figcaption>" if caption else ""
    return f'<figure class="content-image">{picture}{label}</figure>'


def build_writings(site: dict[str, Any], articles: list[dict[str, Any]]) -> None:
    articles = sorted(articles, key=lambda item: item["date"], reverse=True)
    main = render(
        read_text(TEMPLATES / "writings-index.html"),
        root="../",
        intro=escape(load_json(CONTENT / "page_copy.json")["writings_intro"]),
        quote=escape(load_json(CONTENT / "page_copy.json")["writings_quote"]),
        hero_image=page_image(
            "writings",
            "../",
            HERO_IMAGE_SIZES,
            priority=True,
            lightbox=True,
        ),
        articles="".join(article_row(article, "../") for article in articles),
    )
    write_page(
        "writings/index.html",
        title=f"藝評．文章｜{site['name_zh']}",
        description="沈東榮的藝術評論、創作筆記與作品故事。",
        main=main,
        root="../",
        active="writings",
        body_class="page-writings",
    )

    detail_template = read_text(TEMPLATES / "article-detail.html")
    for article in articles:
        detail = render(
            detail_template,
            root="../../",
            date=escape(article["date"]),
            date_display=date_display(article["date"]),
            category_zh=escape(article["category_zh"]),
            category_en=escape(article["category_en"]),
            display_title=display_title(article),
            slug=escape(article["slug"]),
            summary=escape(article["summary"]),
            article_image=responsive_image(
                article["image"],
                article["image_alt"],
                "../../",
                DETAIL_IMAGE_SIZES,
                priority=True,
                lightbox=True,
            ),
            body=render_article_blocks(article["body"]) + "".join(inline_content_image(name, "") for name in article.get("gallery", [])),
        )
        write_page(
            f"writings/{article['slug']}/index.html",
            title=f"{article['title']}｜{site['name_zh']}",
            description=article["summary"],
            main=detail,
            root="../../",
            active="writings",
            body_class="page-article-detail" + (" page-publication" if article["category"] == "publications" else ""),
            social_image=article["image"],
        )


def build_contact(site: dict[str, Any]) -> None:
    data = load_json(CONTENT / "contact.json")
    def cards(group: str) -> str:
        return "".join(
            f'<a class="social-card" href="{escape(item["url"])}" target="_blank" rel="noopener noreferrer">'
            + responsive_image(item["image"], f'{item["owner"]} {item["platform"]} QR code', "../", "180px")
            + f'<h3>{escape(item["platform"])}</h3><p>{escape(item["handle"])}</p>'
            f'<span>前往 {escape(item["platform"])} ↗</span></a>'
            for item in data["social_links"] if item["group"] == group
        )
    main = render(
        read_text(TEMPLATES / "contact.html"),
        root="../",
        signature_image=page_image(
            "contact_signature",
            "../",
            "190px",
            css_class="contact-signature",
        ),
        intro=escape(data["intro"]),
        email=escape(data["email"]),
        official_url=escape(data["official_url"]),
        logo_image=page_image("contact_logo", "../", "225px"),
        official_cards=cards("official"),
        artist_cards=cards("artist"),
    )
    write_page(
        "contact/index.html",
        title=f"聯絡我們｜{site['name_zh']}",
        description=data["intro"],
        main=main,
        root="../",
        active="contact",
        body_class="page-contact",
    )


_BUILD_LOCK = threading.Lock()


def stamp_site_version(destination: Path) -> str:
    """依整站產物產生一致版本，最後才寫入版本清單，隨整站一起發布。"""
    digest = hashlib.sha256()
    for path in sorted(destination.rglob("*")):
        if path.is_file() and path.name != "site-version.json":
            digest.update(path.relative_to(destination).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
    version = digest.hexdigest()[:16]
    for path in destination.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("__SITE_BUILD_VERSION__", version), encoding="utf-8")
    (destination / "site-version.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    return version


def build(progress=None) -> BuildReport:
    """Publish a complete local build only after all generation succeeds."""
    global DIST, RESPONSIVE_OUTPUT
    with _BUILD_LOCK:
        destination = DIST
        work_dir = ROOT / ".codex-work"
        work_dir.mkdir(exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="site-build-", dir=work_dir))
        previous = work_dir / f"previous-site-{uuid.uuid4().hex}"
        try:
            DIST = staging
            RESPONSIVE_OUTPUT = staging / "assets/images/responsive"
            report = _build_current(progress)
            if progress:
                progress("完成建置，更新本機預覽…")
            if destination.exists():
                destination.rename(previous)
            try:
                staging.rename(destination)
            except OSError:
                if previous.exists():
                    previous.rename(destination)
                raise
            if previous.exists():
                try:
                    shutil.rmtree(previous)
                except OSError:
                    # Windows may still be serving an old file. The new site is
                    # already complete; a cleanup issue must not undo success.
                    if progress:
                        progress("網站已更新；舊版暫存仍被使用，暫時保留。")
            return report
        finally:
            DIST = destination
            RESPONSIVE_OUTPUT = destination / "assets/images/responsive"
            if staging.exists():
                shutil.rmtree(staging)


def _build_current(progress=None) -> BuildReport:
    global IMAGE_CATALOG

    site = load_json(CONTENT / "site.json")
    works = load_records("works")
    articles = load_records("articles")
    exhibition_details = load_records("exhibition_details")

    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "assets").mkdir(parents=True)
    shutil.copytree(ROOT / "static" / "css", DIST / "assets" / "css")
    shutil.copytree(ROOT / "static" / "js", DIST / "assets" / "js")
    (DIST / "assets" / "images").mkdir(parents=True)
    shutil.copy2(ROOT / "static" / "favicon.svg", DIST / "assets" / "favicon.svg")
    actions_build = os.environ.get("SITE_ACTIONS_CACHE") == "1"
    IMAGE_CATALOG, image_report = build_responsive_images(
        IMAGE_SOURCE, RESPONSIVE_OUTPUT, cache_dir=ROOT / ".codex-work/image-cache",
        cloud_build=actions_build or os.environ.get("CF_PAGES") == "1",
        actions_cache=ROOT / ".codex-work/actions-images" if actions_build else None,
        progress=progress)
    if progress:
        progress("圖片已完成，產生各頁 HTML…")

    build_home(site)
    build_about(site)
    build_chronology(site)
    build_works(site, works)
    build_exhibitions(site, works, exhibition_details)
    build_classes(site)
    build_writings(site, articles)
    build_contact(site)
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    stamp_site_version(DIST)

    page_count = len(list(DIST.rglob("*.html")))
    report = BuildReport(page_count=page_count, images=image_report)
    print(
        f"Built {page_count} pages and {image_report.variant_count} responsive image variants "
        f"from {image_report.source_count} sources in {DIST}"
    )
    return report


if __name__ == "__main__":
    print("開始建置靜態網站", flush=True)
    build()
