from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import random
import re
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
import zipfile

from .config import AppConfig, get_desktop_path
from .fs_times import get_file_times, set_file_times
from .i18n import format_short_date, tr

SUPPORTED_EXTS = {".docx", ".pptx", ".xlsx"}

# Schema order for docProps/app.xml (CT_Properties)
APP_XML_ORDER = [
    "Template",
    "Manager",
    "Company",
    "Pages",
    "Words",
    "Characters",
    "PresentationFormat",
    "Lines",
    "Paragraphs",
    "Slides",
    "Notes",
    "TotalTime",
    "HiddenSlides",
    "MMClips",
    "ScaleCrop",
    "HeadingPairs",
    "TitlesOfParts",
    "LinksUpToDate",
    "CharactersWithSpaces",
    "SharedDoc",
    "HyperlinkBase",
    "HLinks",
    "HyperlinksChanged",
    "DigSig",
    "Application",
    "AppVersion",
    "DocSecurity",
]

APP_NAMES = {
    ".docx": "Microsoft Office Word",
    ".pptx": "Microsoft Office PowerPoint",
    ".xlsx": "Microsoft Excel",
}

CORE_REL_TYPE = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
APP_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties"
CORE_CONTENT_TYPE = "application/vnd.openxmlformats-package.core-properties+xml"
APP_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.extended-properties+xml"


@dataclass
class DocumentMetadata:
    filepath: Path
    ext: str
    creator: str = ""
    last_modified_by: str = ""
    created: str = ""
    modified: str = ""
    last_printed: str = ""
    revision: str = ""
    total_time: str = ""
    application: str = ""
    company: str = ""
    manager: str = ""
    title: str = ""
    words: int = 0
    slides: int = 0
    sheets: int = 0
    cells: int = 0
    fs_created: str = ""
    fs_modified: str = ""
    created_dt: datetime | None = None
    modified_dt: datetime | None = None


@dataclass
class FieldPreview:
    old_val: str
    new_val: str
    changed: bool = False
    removed: bool = False


@dataclass
class MetadataPreview:
    creator: FieldPreview
    last_modified_by: FieldPreview
    created: FieldPreview
    modified: FieldPreview
    total_time: FieldPreview
    revision: FieldPreview
    application: FieldPreview
    company: FieldPreview
    os_times: FieldPreview
    has_changes: bool = False


@dataclass
class ProcessResult:
    source: Path
    output: Path
    mode: str
    volume_summary: str
    author: str
    created_local: str
    modified_local: str
    total_minutes: int | None
    revisions: int | None
    fs_synced: bool


def _local_tz():
    return datetime.now().astimezone().tzinfo


def _parse_iso_to_local_dt(iso_str: str) -> datetime | None:
    if not iso_str:
        return None
    try:
        cleaned = iso_str.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_local_tz())
    except Exception:
        return None


def _format_iso_to_local(iso_str: str) -> str:
    dt = _parse_iso_to_local_dt(iso_str)
    if dt is not None:
        return dt.strftime("%Y-%m-%d %H:%M")
    return iso_str


def parse_local_dt(value: str) -> datetime:
    value = value.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            dt = datetime.strptime(value, fmt)
        except ValueError:
            continue
        if not (1980 <= dt.year <= 2099):
            raise ValueError(f"Year out of supported range (1980-2099): {dt.year}")
        return dt.replace(tzinfo=_local_tz())
    raise ValueError(f"Invalid datetime format: '{value}'. Expected YYYY-MM-DD HH:MM")


def _extract_volume(zin: zipfile.ZipFile, ext: str) -> tuple[int, int, int, int]:
    """Return (words, slides, sheets, non_empty_cells)."""
    words = 0
    slides = 0
    sheets = 0
    cells = 0
    names = zin.namelist()

    if ext == ".docx":
        for target in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
            if target in names:
                root = ET.fromstring(zin.read(target))
                texts = [el.text for el in root.iter() if el.tag.endswith("}t") and el.text]
                words += len(re.findall(r"\w+", " ".join(texts), flags=re.UNICODE))

    elif ext == ".pptx":
        slide_files = [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        slides = len(slide_files)
        for sf in slide_files:
            root = ET.fromstring(zin.read(sf))
            texts = [el.text for el in root.iter() if el.tag.endswith("}t") and el.text]
            words += len(re.findall(r"\w+", " ".join(texts), flags=re.UNICODE))

    elif ext == ".xlsx":
        sheet_files = [n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
        sheets = len(sheet_files)
        for sf in sheet_files:
            root = ET.fromstring(zin.read(sf))
            for el in root.iter():
                if el.tag.endswith("}c") and len(el) > 0:
                    cells += 1
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zin.read("xl/sharedStrings.xml"))
            texts = [el.text for el in root.iter() if el.tag.endswith("}t") and el.text]
            words += len(re.findall(r"\w+", " ".join(texts), flags=re.UNICODE))

    return words, slides, sheets, cells


def _extract_core_dates(core_bytes: bytes | None) -> tuple[datetime | None, datetime | None]:
    if not core_bytes:
        return None, None
    try:
        root = ET.fromstring(core_bytes)
        c_dt = None
        m_dt = None
        for el in root:
            local = el.tag.split("}")[-1]
            text = (el.text or "").strip()
            if local == "created":
                c_dt = _parse_iso_to_local_dt(text)
            elif local == "modified":
                m_dt = _parse_iso_to_local_dt(text)
        return c_dt, m_dt
    except Exception:
        return None, None


def inspect_file(filepath: Path) -> DocumentMetadata:
    ext = filepath.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported file format: {ext}")

    meta = DocumentMetadata(filepath=filepath, ext=ext)
    fs_c, fs_m = get_file_times(filepath)
    if fs_c:
        meta.fs_created = fs_c.strftime("%Y-%m-%d %H:%M")
    if fs_m:
        meta.fs_modified = fs_m.strftime("%Y-%m-%d %H:%M")

    with zipfile.ZipFile(filepath, "r") as zin:
        names = zin.namelist()
        meta.words, meta.slides, meta.sheets, meta.cells = _extract_volume(zin, ext)

        if "docProps/core.xml" in names:
            root = ET.fromstring(zin.read("docProps/core.xml"))
            for el in root:
                local = el.tag.split("}")[-1]
                text = (el.text or "").strip()
                if local == "creator":
                    meta.creator = text
                elif local == "lastModifiedBy":
                    meta.last_modified_by = text
                elif local == "created":
                    meta.created = _format_iso_to_local(text)
                    meta.created_dt = _parse_iso_to_local_dt(text)
                elif local == "modified":
                    meta.modified = _format_iso_to_local(text)
                    meta.modified_dt = _parse_iso_to_local_dt(text)
                elif local == "lastPrinted":
                    meta.last_printed = _format_iso_to_local(text)
                elif local == "revision":
                    meta.revision = text
                elif local == "title":
                    meta.title = text

        if "docProps/app.xml" in names:
            root = ET.fromstring(zin.read("docProps/app.xml"))
            for el in root:
                local = el.tag.split("}")[-1]
                text = (el.text or "").strip()
                if local == "TotalTime":
                    meta.total_time = text
                elif local == "Application":
                    meta.application = text
                elif local == "Company":
                    meta.company = text
                elif local == "Manager":
                    meta.manager = text

    return meta


def generate_dates(
    cfg: AppConfig,
    original_created: datetime | None = None,
    original_modified: datetime | None = None,
) -> tuple[datetime | None, datetime | None]:
    """
    Generate target (created_dt, modified_dt) according to cfg.
    Returns (None, None) when date_mode == "keep" (preserving original timestamps).
    When keep_original_created is True, returns (original_created, new_modified_dt).
    """
    if cfg.date_mode == "keep":
        return original_created, original_modified

    if cfg.date_mode == "manual":
        modified_dt = parse_local_dt(cfg.manual_modified)
        if cfg.keep_original_created:
            if original_created is not None and modified_dt < original_created:
                raise ValueError("Modified date cannot be earlier than original Created date.")
            return original_created, modified_dt
        created_dt = parse_local_dt(cfg.manual_created)
        if modified_dt < created_dt:
            raise ValueError("Modified date cannot be earlier than Created date.")
        return created_dt, modified_dt

    # Random mode
    h_start = int(cfg.hour_start)
    h_end = int(cfg.hour_end)
    if not (0 <= h_start <= 23) or not (0 <= h_end <= 23):
        raise ValueError("Hour window values must be between 0 and 23.")
    if h_start > h_end:
        raise ValueError("Start hour cannot exceed end hour.")

    now_local = datetime.now().astimezone()
    tz = now_local.tzinfo

    if cfg.keep_original_created:
        created_dt = original_created
        base_created = original_created or (now_local - timedelta(days=3))
    else:
        d_min = int(cfg.days_ago_min)
        d_max = int(cfg.days_ago_max)
        if d_min < 0 or d_max < 0:
            raise ValueError("Days ago must be 0 or greater.")
        if d_min > d_max:
            raise ValueError("Minimum days ago cannot exceed maximum days ago.")

        days_ago = random.randint(d_min, d_max)
        created_day = (now_local - timedelta(days=days_ago)).date()

        max_c_hour = h_end
        if days_ago == 0:
            max_c_hour = min(h_end, max(0, now_local.hour - 1))
            min_c_hour = min(h_start, max_c_hour)
        else:
            min_c_hour = h_start

        c_hour = random.randint(min_c_hour, max_c_hour)
        c_minute = random.randint(0, 59)
        c_second = random.randint(0, 59)
        created_dt = datetime(
            created_day.year,
            created_day.month,
            created_day.day,
            c_hour,
            c_minute,
            c_second,
            tzinfo=tz,
        )
        if created_dt >= now_local:
            created_dt = now_local - timedelta(minutes=random.randint(45, 180))
        base_created = created_dt

    if cfg.modified_near_now:
        if h_start <= now_local.hour <= h_end:
            earliest_today = now_local.replace(hour=h_start, minute=0, second=0, microsecond=0)
            latest_today = now_local - timedelta(minutes=random.randint(6, 20))
            if latest_today <= earliest_today:
                latest_today = now_local - timedelta(minutes=2)
            min_bound = max(earliest_today, now_local - timedelta(hours=4), base_created + timedelta(minutes=10))
            if min_bound >= latest_today:
                min_bound = min(earliest_today, latest_today - timedelta(minutes=1))
            delta_sec = max(60, int((latest_today - min_bound).total_seconds()))
            modified_dt = min_bound + timedelta(seconds=random.randint(0, delta_sec))
        else:
            target_day = (now_local - timedelta(days=1)).date()
            low_h = max(h_start, h_end - 4)
            m_hour = random.randint(low_h, h_end)
            m_minute = random.randint(0, 59)
            m_second = random.randint(0, 59)
            modified_dt = datetime(
                target_day.year,
                target_day.month,
                target_day.day,
                m_hour,
                m_minute,
                m_second,
                tzinfo=tz,
            )
            if modified_dt <= base_created:
                modified_dt = base_created + timedelta(minutes=random.randint(30, 120))
    else:
        span_seconds = max(300, int((now_local - base_created).total_seconds()))
        chosen = None
        for _ in range(30):
            cand = base_created + timedelta(seconds=random.randint(60, span_seconds))
            if h_start <= cand.hour <= h_end and cand <= now_local:
                chosen = cand
                break
        modified_dt = chosen or (base_created + timedelta(seconds=random.randint(60, span_seconds)))

    if original_created is not None and cfg.keep_original_created and modified_dt < original_created:
        modified_dt = original_created + timedelta(minutes=random.randint(15, 90))

    return created_dt, modified_dt


def estimate_effort_range(ext: str, words: int, slides: int, sheets: int, cells: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return ((min_minutes, max_minutes), (min_revisions, max_revisions)) for live preview."""
    if ext == ".docx":
        lo_m = max(18, int(round(14 + words / 11.5)))
        hi_m = max(lo_m, int(round(22 + words / 8.5)))
        lo_r = max(4, int(round(lo_m / 10.5)))
        hi_r = max(lo_r, int(round(hi_m / 7.5)))
    elif ext == ".pptx":
        lo_m = max(20, int(round(max(1, slides) * 8.0 + words / 14.5)))
        hi_m = max(lo_m, int(round(max(1, slides) * 12.0 + words / 11.0)))
        lo_r = max(4, int(round(lo_m / 11.0)))
        hi_r = max(lo_r, int(round(hi_m / 8.0)))
    else:
        lo_m = max(15, int(round(max(1, sheets) * 10.0 + cells / 7.0)))
        hi_m = max(lo_m, int(round(max(1, sheets) * 16.0 + cells / 4.0)))
        lo_r = max(3, int(round(lo_m / 13.0)))
        hi_r = max(lo_r, int(round(hi_m / 9.0)))
    return (lo_m, hi_m), (lo_r, hi_r)


def estimate_effort(ext: str, words: int, slides: int, sheets: int, cells: int) -> tuple[int, int]:
    if ext == ".docx":
        base_mins = random.uniform(14, 22)
        writing_mins = words / random.uniform(8.5, 11.5)
        total_minutes = max(18, int(round(base_mins + writing_mins)))
        revisions = max(4, int(round(total_minutes / random.uniform(7.5, 10.5))))
    elif ext == ".pptx":
        slide_mins = max(1, slides) * random.uniform(8.0, 12.0)
        text_mins = words / random.uniform(11.0, 14.5)
        total_minutes = max(20, int(round(slide_mins + text_mins)))
        revisions = max(4, int(round(total_minutes / random.uniform(8.0, 11.0))))
    else:  # .xlsx
        sheet_mins = max(1, sheets) * random.uniform(10.0, 16.0)
        cell_mins = cells / random.uniform(4.0, 7.0)
        total_minutes = max(15, int(round(sheet_mins + cell_mins)))
        revisions = max(3, int(round(total_minutes / random.uniform(9.0, 13.0))))
    return total_minutes, revisions


def preview_metadata_changes(meta: DocumentMetadata, cfg: AppConfig, lang: str = "en") -> MetadataPreview:
    """Compute an instant, zero-disk-I/O live preview of how `meta` will change under `cfg`."""
    dash = "\u2014"
    now_local = datetime.now().astimezone()

    old_comp = " / ".join(x for x in (meta.company, meta.manager) if x)
    old_os = f"{meta.fs_created or dash}  \u00b7  {meta.fs_modified or dash}"
    old_time = tr(lang, "unit_min", n=meta.total_time) if meta.total_time else ""

    if cfg.mode == "strip":
        f_creator = FieldPreview(meta.creator, "", changed=bool(meta.creator), removed=bool(meta.creator))
        f_lmb = FieldPreview(meta.last_modified_by, "", changed=bool(meta.last_modified_by), removed=bool(meta.last_modified_by))

        if cfg.strip_reset_dates:
            now_str = now_local.strftime("%Y-%m-%d %H:%M")
            f_created = FieldPreview(meta.created, now_str, changed=meta.created != now_str)
            f_modified = FieldPreview(meta.modified, now_str, changed=meta.modified != now_str)
        else:
            f_created = FieldPreview(meta.created, meta.created, changed=False)
            f_modified = FieldPreview(meta.modified, meta.modified, changed=False)

        if meta.total_time:
            zero_str = tr(lang, "unit_min", n="0")
            f_time = FieldPreview(old_time, zero_str, changed=meta.total_time != "0")
        else:
            f_time = FieldPreview("", "", changed=False)

        f_rev = FieldPreview(meta.revision, "1", changed=meta.revision != "1")
        f_app = FieldPreview(meta.application, meta.application, changed=False)
        f_comp = FieldPreview(old_comp, "", changed=bool(old_comp), removed=bool(old_comp))

        if cfg.sync_fs_timestamps and cfg.strip_reset_dates:
            now_str = now_local.strftime("%Y-%m-%d %H:%M")
            new_os = f"{now_str}  \u00b7  {now_str}"
            f_os = FieldPreview(old_os, new_os, changed=old_os != new_os)
        else:
            f_os = FieldPreview(old_os, old_os, changed=False)

        any_changed = any(
            f.changed for f in (f_creator, f_lmb, f_created, f_modified, f_time, f_rev, f_app, f_comp, f_os)
        )
        return MetadataPreview(
            creator=f_creator,
            last_modified_by=f_lmb,
            created=f_created,
            modified=f_modified,
            total_time=f_time,
            revision=f_rev,
            application=f_app,
            company=f_comp,
            os_times=f_os,
            has_changes=any_changed,
        )

    # ---- EDIT MODE ----
    new_creator = cfg.author.strip() or meta.creator
    f_creator = FieldPreview(meta.creator, new_creator, changed=bool(cfg.author.strip()) and new_creator != meta.creator)

    raw_lmb = cfg.author.strip() if cfg.sync_last_modified_by else cfg.last_modified_by.strip()
    new_lmb = raw_lmb or meta.last_modified_by
    f_lmb = FieldPreview(meta.last_modified_by, new_lmb, changed=bool(raw_lmb) and new_lmb != meta.last_modified_by)

    # Dates preview
    os_c_preview = meta.fs_created or dash
    os_m_preview = meta.fs_modified or dash

    if cfg.date_mode == "keep":
        f_created = FieldPreview(meta.created, meta.created, changed=False)
        f_modified = FieldPreview(meta.modified, meta.modified, changed=False)
    elif cfg.date_mode == "manual":
        if cfg.keep_original_created:
            f_created = FieldPreview(meta.created, meta.created, changed=False)
            os_c_preview = meta.created or meta.fs_created or dash
        else:
            try:
                c_dt = parse_local_dt(cfg.manual_created)
                c_str = c_dt.strftime("%Y-%m-%d %H:%M")
                f_created = FieldPreview(meta.created, c_str, changed=c_str != meta.created)
                os_c_preview = c_str
            except ValueError:
                f_created = FieldPreview(meta.created, meta.created, changed=False)

        try:
            m_dt = parse_local_dt(cfg.manual_modified)
            m_str = m_dt.strftime("%Y-%m-%d %H:%M")
            f_modified = FieldPreview(meta.modified, m_str, changed=m_str != meta.modified)
            os_m_preview = m_str
        except ValueError:
            f_modified = FieldPreview(meta.modified, meta.modified, changed=False)
    else:
        # Random mode preview
        h_s, h_e = cfg.hour_start, cfg.hour_end
        if cfg.keep_original_created:
            f_created = FieldPreview(meta.created, meta.created, changed=False)
            os_c_preview = meta.created or meta.fs_created or dash
        else:
            d_min = max(0, int(cfg.days_ago_min))
            d_max = max(d_min, int(cfg.days_ago_max))
            dt_old = now_local - timedelta(days=d_max)
            dt_new = now_local - timedelta(days=d_min)
            if d_min == d_max:
                c_rng = f"~{format_short_date(dt_old, lang)} ({h_s:02d}\u2013{h_e:02d})"
            else:
                c_rng = f"~{format_short_date(dt_old, lang)}\u2013{format_short_date(dt_new, lang)}"
            f_created = FieldPreview(meta.created, c_rng, changed=True)
            os_c_preview = c_rng

        if cfg.modified_near_now:
            m_rng = f"~{tr(lang, 'tl_today')} ({h_s:02d}\u2013{h_e:02d})"
        else:
            m_rng = f"~{tr(lang, 'tl_between')} ({h_s:02d}\u2013{h_e:02d})"
        f_modified = FieldPreview(meta.modified, m_rng, changed=True)
        os_m_preview = m_rng

    # Edit time & revisions preview
    if cfg.time_mode == "manual":
        m_val = max(0, int(cfg.manual_minutes))
        r_val = max(1, int(cfg.manual_revisions))
        if meta.ext in (".docx", ".pptx") or meta.total_time:
            new_t = tr(lang, "unit_min", n=str(m_val))
            f_time = FieldPreview(old_time, new_t, changed=new_t != old_time)
        else:
            f_time = FieldPreview("", "", changed=False)
        f_rev = FieldPreview(meta.revision, str(r_val), changed=str(r_val) != meta.revision)
    else:
        (lo_m, hi_m), (lo_r, hi_r) = estimate_effort_range(meta.ext, meta.words, meta.slides, meta.sheets, meta.cells)
        if meta.ext in (".docx", ".pptx") or meta.total_time:
            t_lbl = f"~{lo_m}\u2013{hi_m}" if lo_m != hi_m else f"~{lo_m}"
            new_t = tr(lang, "unit_min", n=t_lbl)
            f_time = FieldPreview(old_time, new_t, changed=True)
        else:
            f_time = FieldPreview("", "", changed=False)
        r_lbl = f"~{lo_r}\u2013{hi_r}" if lo_r != hi_r else f"~{lo_r}"
        f_rev = FieldPreview(meta.revision, r_lbl, changed=True)

    # Application tag preview
    target_app = APP_NAMES.get(meta.ext, meta.application) if cfg.normalize_app_tag else meta.application
    f_app = FieldPreview(meta.application, target_app, changed=cfg.normalize_app_tag and target_app != meta.application)

    # Company / Manager preview
    new_comp_only = cfg.company.strip()
    if new_comp_only:
        new_comp = " / ".join(x for x in (new_comp_only, meta.manager) if x)
        f_comp = FieldPreview(old_comp, new_comp, changed=new_comp != old_comp)
    else:
        f_comp = FieldPreview(old_comp, old_comp, changed=False)

    # OS timestamps preview
    if cfg.sync_fs_timestamps and cfg.date_mode != "keep":
        new_os = f"{os_c_preview}  \u00b7  {os_m_preview}"
        f_os = FieldPreview(old_os, new_os, changed=new_os != old_os)
    else:
        f_os = FieldPreview(old_os, old_os, changed=False)

    any_changed = any(
        f.changed for f in (f_creator, f_lmb, f_created, f_modified, f_time, f_rev, f_app, f_comp, f_os)
    )
    return MetadataPreview(
        creator=f_creator,
        last_modified_by=f_lmb,
        created=f_created,
        modified=f_modified,
        total_time=f_time,
        revision=f_rev,
        application=f_app,
        company=f_comp,
        os_times=f_os,
        has_changes=any_changed,
    )


def _find_prefix(xml_text: str, ns_uri: str, default_prefix: str) -> str:
    m = re.search(rf'xmlns:([A-Za-z0-9_.-]+)=["\']{re.escape(ns_uri)}["\']', xml_text)
    return m.group(1) if m else default_prefix


def _ensure_root_namespaces(xml_text: str, root_tag: str, required: dict[str, str]) -> str:
    m = re.search(rf"<{re.escape(root_tag)}(\s[^>]*)?>", xml_text)
    if not m:
        return xml_text
    open_tag = m.group(0)
    additions = []
    for prefix, uri in required.items():
        if not re.search(rf"xmlns:{re.escape(prefix)}=", open_tag):
            additions.append(f' xmlns:{prefix}="{uri}"')
    if not additions:
        return xml_text
    new_open = open_tag[:-1] + "".join(additions) + ">"
    return xml_text[: m.start()] + new_open + xml_text[m.end() :]


def _upsert_xml_tag(xml_text: str, full_tag: str, replacement_xml: str, closing_root_tag: str) -> str:
    pattern = re.compile(
        rf"<{re.escape(full_tag)}(?:\s[^>]*)?(?:>.*?</{re.escape(full_tag)}>|/>)",
        flags=re.DOTALL,
    )
    if pattern.search(xml_text):
        return pattern.sub(lambda _: replacement_xml, xml_text, count=1)

    close_pattern = re.compile(rf"</{re.escape(closing_root_tag)}>")
    if close_pattern.search(xml_text):
        return close_pattern.sub(lambda _: f"{replacement_xml}</{closing_root_tag}>", xml_text, count=1)
    return xml_text


def _remove_xml_tag(xml_text: str, full_tag: str) -> str:
    pattern = re.compile(
        rf"\s*<{re.escape(full_tag)}(?:\s[^>]*)?(?:>.*?</{re.escape(full_tag)}>|/>)",
        flags=re.DOTALL,
    )
    return pattern.sub("", xml_text)


def _upsert_app_tag_ordered(xml_text: str, prefix: str, local_name: str, value: str) -> str:
    full_tag = f"{prefix}{local_name}"
    safe_val = xml_escape(value)
    replacement_xml = f"<{full_tag}>{safe_val}</{full_tag}>"

    existing_pat = re.compile(
        rf"<{re.escape(full_tag)}(?:\s[^>]*)?(?:>.*?</{re.escape(full_tag)}>|/>)",
        flags=re.DOTALL,
    )
    if existing_pat.search(xml_text):
        return existing_pat.sub(lambda _: replacement_xml, xml_text, count=1)

    if local_name in APP_XML_ORDER:
        idx = APP_XML_ORDER.index(local_name)
        for next_name in APP_XML_ORDER[idx + 1 :]:
            next_full = f"{prefix}{next_name}"
            m = re.search(rf"<{re.escape(next_full)}(?:\s|>|/)", xml_text)
            if m:
                return xml_text[: m.start()] + replacement_xml + xml_text[m.start() :]

    root_close = f"</{prefix}Properties>"
    pos = xml_text.rfind(root_close)
    if pos != -1:
        return xml_text[:pos] + replacement_xml + xml_text[pos:]
    return xml_text


def _default_core_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties '
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        "</cp:coreProperties>"
    )


def _default_app_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties '
        'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        "</Properties>"
    )


def patch_core_xml_edit(
    raw_bytes: bytes | None,
    creator: str,
    last_modified_by: str,
    created_utc: str | None,
    modified_utc: str | None,
    revisions: int,
    title: str = "",
    clear_last_printed: bool = False,
) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig") if raw_bytes else _default_core_xml()

    cp = _find_prefix(xml_text, "http://schemas.openxmlformats.org/package/2006/metadata/core-properties", "cp")
    dc = _find_prefix(xml_text, "http://purl.org/dc/elements/1.1/", "dc")
    dcterms = _find_prefix(xml_text, "http://purl.org/dc/terms/", "dcterms")
    xsi = _find_prefix(xml_text, "http://www.w3.org/2001/XMLSchema-instance", "xsi")

    root_tag = f"{cp}:coreProperties"
    xml_text = _ensure_root_namespaces(
        xml_text,
        root_tag,
        {
            cp: "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
            dc: "http://purl.org/dc/elements/1.1/",
            dcterms: "http://purl.org/dc/terms/",
            xsi: "http://www.w3.org/2001/XMLSchema-instance",
        },
    )

    if creator:
        safe_creator = xml_escape(creator)
        xml_text = _upsert_xml_tag(xml_text, f"{dc}:creator", f"<{dc}:creator>{safe_creator}</{dc}:creator>", root_tag)
    if last_modified_by:
        safe_lmb = xml_escape(last_modified_by)
        xml_text = _upsert_xml_tag(
            xml_text,
            f"{cp}:lastModifiedBy",
            f"<{cp}:lastModifiedBy>{safe_lmb}</{cp}:lastModifiedBy>",
            root_tag,
        )
    if title:
        safe_title = xml_escape(title)
        xml_text = _upsert_xml_tag(xml_text, f"{dc}:title", f"<{dc}:title>{safe_title}</{dc}:title>", root_tag)
    if clear_last_printed:
        xml_text = _remove_xml_tag(xml_text, f"{cp}:lastPrinted")

    xml_text = _upsert_xml_tag(xml_text, f"{cp}:revision", f"<{cp}:revision>{revisions}</{cp}:revision>", root_tag)

    if created_utc is not None:
        xml_text = _upsert_xml_tag(
            xml_text,
            f"{dcterms}:created",
            f'<{dcterms}:created {xsi}:type="{dcterms}:W3CDTF">{created_utc}</{dcterms}:created>',
            root_tag,
        )
    if modified_utc is not None:
        xml_text = _upsert_xml_tag(
            xml_text,
            f"{dcterms}:modified",
            f'<{dcterms}:modified {xsi}:type="{dcterms}:W3CDTF">{modified_utc}</{dcterms}:modified>',
            root_tag,
        )

    ET.fromstring(xml_text.encode("utf-8"))
    return xml_text.encode("utf-8")


def patch_core_xml_strip(raw_bytes: bytes | None, reset_dates: bool, now_utc: str) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig") if raw_bytes else _default_core_xml()

    cp = _find_prefix(xml_text, "http://schemas.openxmlformats.org/package/2006/metadata/core-properties", "cp")
    dc = _find_prefix(xml_text, "http://purl.org/dc/elements/1.1/", "dc")
    dcterms = _find_prefix(xml_text, "http://purl.org/dc/terms/", "dcterms")
    xsi = _find_prefix(xml_text, "http://www.w3.org/2001/XMLSchema-instance", "xsi")

    root_tag = f"{cp}:coreProperties"
    xml_text = _ensure_root_namespaces(
        xml_text,
        root_tag,
        {
            cp: "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
            dc: "http://purl.org/dc/elements/1.1/",
            dcterms: "http://purl.org/dc/terms/",
            xsi: "http://www.w3.org/2001/XMLSchema-instance",
        },
    )

    for tag in (
        f"{dc}:creator",
        f"{cp}:lastModifiedBy",
        f"{dc}:title",
        f"{dc}:subject",
        f"{dc}:description",
        f"{cp}:keywords",
        f"{cp}:category",
        f"{cp}:contentStatus",
        f"{cp}:lastPrinted",
    ):
        xml_text = _remove_xml_tag(xml_text, tag)

    xml_text = _upsert_xml_tag(xml_text, f"{cp}:revision", f"<{cp}:revision>1</{cp}:revision>", root_tag)

    if reset_dates:
        xml_text = _upsert_xml_tag(
            xml_text,
            f"{dcterms}:created",
            f'<{dcterms}:created {xsi}:type="{dcterms}:W3CDTF">{now_utc}</{dcterms}:created>',
            root_tag,
        )
        xml_text = _upsert_xml_tag(
            xml_text,
            f"{dcterms}:modified",
            f'<{dcterms}:modified {xsi}:type="{dcterms}:W3CDTF">{now_utc}</{dcterms}:modified>',
            root_tag,
        )

    ET.fromstring(xml_text.encode("utf-8"))
    return xml_text.encode("utf-8")


def patch_app_xml_edit(
    raw_bytes: bytes | None,
    total_minutes: int,
    ext: str,
    words: int,
    normalize_app_tag: bool,
    company: str = "",
) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig") if raw_bytes else _default_app_xml()

    ep_uri = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    m_pref = re.search(rf'xmlns:([A-Za-z0-9_.-]+)=["\']{re.escape(ep_uri)}["\']', xml_text)
    prefix = f"{m_pref.group(1)}:" if m_pref else ""

    if company:
        xml_text = _upsert_app_tag_ordered(xml_text, prefix, "Company", company)

    if ext in (".docx", ".pptx"):
        xml_text = _upsert_app_tag_ordered(xml_text, prefix, "TotalTime", str(total_minutes))
    elif re.search(rf"<{re.escape(prefix)}TotalTime(?:\s|>|/)", xml_text):
        xml_text = _upsert_app_tag_ordered(xml_text, prefix, "TotalTime", str(total_minutes))

    if normalize_app_tag:
        xml_text = _upsert_app_tag_ordered(xml_text, prefix, "Application", APP_NAMES[ext])

    if ext == ".docx" and words > 0:
        words_pat = re.compile(rf"<{re.escape(prefix)}Words(?:\s[^>]*)?(?:>0?</{re.escape(prefix)}Words>|/>)")
        if words_pat.search(xml_text):
            xml_text = words_pat.sub(f"<{prefix}Words>{words}</{prefix}Words>", xml_text, count=1)

    ET.fromstring(xml_text.encode("utf-8"))
    return xml_text.encode("utf-8")


def patch_app_xml_strip(raw_bytes: bytes | None) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig") if raw_bytes else _default_app_xml()

    ep_uri = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    m_pref = re.search(rf'xmlns:([A-Za-z0-9_.-]+)=["\']{re.escape(ep_uri)}["\']', xml_text)
    prefix = f"{m_pref.group(1)}:" if m_pref else ""

    for local in ("Manager", "Company", "HyperlinkBase", "Template"):
        xml_text = _remove_xml_tag(xml_text, f"{prefix}{local}")

    if re.search(rf"<{re.escape(prefix)}TotalTime(?:\s|>|/)", xml_text):
        xml_text = _upsert_app_tag_ordered(xml_text, prefix, "TotalTime", "0")

    ET.fromstring(xml_text.encode("utf-8"))
    return xml_text.encode("utf-8")


def patch_settings_rsids(raw_bytes: bytes, revisions: int) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig")
    rsids_match = re.search(r"(<w:rsids\b[^>]*>)(.*?)(</w:rsids>)", xml_text, flags=re.DOTALL)
    if not rsids_match:
        return raw_bytes

    open_tag, inner, close_tag = rsids_match.groups()
    existing = set(re.findall(r'w:val=["\']([0-9A-Fa-f]{8})["\']', inner))
    target_count = min(14, max(4, revisions // 2))

    added = []
    while len(existing) < target_count:
        new_id = f"{random.randint(0, 0xFFFFFFFF):08X}"
        if new_id not in existing:
            existing.add(new_id)
            added.append(f'<w:rsid w:val="{new_id}"/>')

    if not added:
        return raw_bytes

    patched = xml_text[: rsids_match.start()] + f"{open_tag}{inner}{''.join(added)}{close_tag}" + xml_text[rsids_match.end() :]
    ET.fromstring(patched.encode("utf-8"))
    return patched.encode("utf-8")


def _ensure_content_types(raw_bytes: bytes, ensure_core: bool, ensure_app: bool) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig")
    additions = []
    if ensure_core and "/docProps/core.xml" not in xml_text:
        additions.append(f'<Override PartName="/docProps/core.xml" ContentType="{CORE_CONTENT_TYPE}"/>')
    if ensure_app and "/docProps/app.xml" not in xml_text:
        additions.append(f'<Override PartName="/docProps/app.xml" ContentType="{APP_CONTENT_TYPE}"/>')
    if not additions:
        return raw_bytes

    idx = xml_text.rfind("</Types>")
    if idx == -1:
        return raw_bytes
    patched = xml_text[:idx] + "".join(additions) + xml_text[idx:]
    ET.fromstring(patched.encode("utf-8"))
    return patched.encode("utf-8")


def _ensure_root_rels(raw_bytes: bytes, ensure_core: bool, ensure_app: bool) -> bytes:
    xml_text = raw_bytes.decode("utf-8-sig")
    existing_ids = {int(n) for n in re.findall(r'Id=["\']rId(\d+)["\']', xml_text)}
    next_id = max(existing_ids, default=0) + 1

    additions = []
    if ensure_core and "docProps/core.xml" not in xml_text:
        additions.append(f'<Relationship Id="rId{next_id}" Type="{CORE_REL_TYPE}" Target="docProps/core.xml"/>')
        next_id += 1
    if ensure_app and "docProps/app.xml" not in xml_text:
        additions.append(f'<Relationship Id="rId{next_id}" Type="{APP_REL_TYPE}" Target="docProps/app.xml"/>')
    if not additions:
        return raw_bytes

    idx = xml_text.rfind("</Relationships>")
    if idx == -1:
        return raw_bytes
    patched = xml_text[:idx] + "".join(additions) + xml_text[idx:]
    ET.fromstring(patched.encode("utf-8"))
    return patched.encode("utf-8")


def _make_zipinfo(filename: str, dt: datetime, compress_type: int = zipfile.ZIP_DEFLATED) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(filename=filename)
    zi.date_time = (
        max(1980, dt.year),
        dt.month,
        dt.day,
        dt.hour,
        dt.minute,
        dt.second - (dt.second % 2),
    )
    zi.compress_type = compress_type
    zi.create_system = 0
    return zi


def resolve_output_path(src_path: Path, cfg: AppConfig) -> Path:
    mode = cfg.output_mode
    if mode == "overwrite":
        return src_path
    if mode == "alongside":
        suffix_tag = "_stripped" if cfg.mode == "strip" else "_edited"
        return src_path.with_name(f"{src_path.stem}{suffix_tag}{src_path.suffix}")
    if mode == "custom":
        if not cfg.custom_output_dir.strip():
            raise ValueError("Custom output folder is not specified.")
        out_dir = Path(cfg.custom_output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dst = out_dir / src_path.name
        if dst.resolve() == src_path.resolve():
            dst = out_dir / f"{src_path.stem}_1{src_path.suffix}"
        return dst

    desktop = get_desktop_path()
    desktop.mkdir(parents=True, exist_ok=True)
    dst = desktop / src_path.name
    if dst.resolve() == src_path.resolve():
        dst = desktop / f"{src_path.stem}_1{src_path.suffix}"
    return dst


def process_file(src_path: Path, cfg: AppConfig) -> ProcessResult:
    ext = src_path.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported format: {ext}")

    dst_path = resolve_output_path(src_path, cfg)
    now_local = datetime.now().astimezone()
    now_utc = now_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    orig_fs_c, orig_fs_m = get_file_times(src_path)

    with zipfile.ZipFile(src_path, "r") as zin:
        words, slides, sheets, cells = _extract_volume(zin, ext)
        namelist = zin.namelist()
        has_core = "docProps/core.xml" in namelist
        has_app = "docProps/app.xml" in namelist

        core_bytes = zin.read("docProps/core.xml") if has_core else None
        app_bytes = zin.read("docProps/app.xml") if has_app else None

        orig_xml_c, orig_xml_m = _extract_core_dates(core_bytes)
        orig_c_eff = orig_xml_c or orig_fs_c
        orig_m_eff = orig_xml_m or orig_fs_m

        if cfg.mode == "edit":
            created_dt, modified_dt = generate_dates(cfg, original_created=orig_c_eff, original_modified=orig_m_eff)

            if cfg.date_mode == "keep":
                created_utc = None
                modified_utc = None
                zip_dt = orig_m_eff or now_local
            else:
                created_utc = (
                    None
                    if cfg.keep_original_created
                    else (created_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if created_dt else None)
                )
                modified_utc = modified_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if modified_dt else None
                zip_dt = modified_dt or now_local

            if cfg.time_mode == "manual":
                total_minutes = int(cfg.manual_minutes)
                revisions = int(cfg.manual_revisions)
                if total_minutes < 0:
                    raise ValueError("Edit time (minutes) must be 0 or greater.")
                if revisions < 1:
                    raise ValueError("Revisions count must be 1 or greater.")
            else:
                total_minutes, revisions = estimate_effort(ext, words, slides, sheets, cells)

            creator = cfg.author.strip()
            lmb = creator if cfg.sync_last_modified_by else cfg.last_modified_by.strip()
            title = cfg.title.strip()
            company = cfg.company.strip()

            new_core = patch_core_xml_edit(
                core_bytes,
                creator,
                lmb,
                created_utc,
                modified_utc,
                revisions,
                title=title,
                clear_last_printed=cfg.clear_last_printed,
            )
            new_app = patch_app_xml_edit(
                app_bytes,
                total_minutes,
                ext,
                words,
                cfg.normalize_app_tag,
                company=company,
            )
        else:
            created_dt = now_local if cfg.strip_reset_dates else orig_c_eff
            modified_dt = now_local if cfg.strip_reset_dates else orig_m_eff
            zip_dt = modified_dt or now_local
            total_minutes = 0
            revisions = 1
            creator = ""
            new_core = patch_core_xml_strip(core_bytes, cfg.strip_reset_dates, now_utc)
            new_app = patch_app_xml_strip(app_bytes) if has_app else None

        ensure_core = not has_core
        ensure_app = (new_app is not None) and (not has_app)

        tmp_fd, tmp_name = tempfile.mkstemp(suffix=ext, dir=str(dst_path.parent))
        tmp_path = Path(tmp_name)
        try:
            os.close(tmp_fd)

            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    if item.filename in ("docProps/core.xml", "docProps/app.xml"):
                        continue
                    data = zin.read(item.filename)
                    if item.filename == "[Content_Types].xml" and (ensure_core or ensure_app):
                        data = _ensure_content_types(data, ensure_core, ensure_app)
                    elif item.filename == "_rels/.rels" and (ensure_core or ensure_app):
                        data = _ensure_root_rels(data, ensure_core, ensure_app)
                    elif (
                        cfg.mode == "edit"
                        and cfg.patch_word_rsids
                        and ext == ".docx"
                        and item.filename == "word/settings.xml"
                    ):
                        data = patch_settings_rsids(data, revisions)

                    zi = _make_zipinfo(item.filename, zip_dt, item.compress_type)
                    zout.writestr(zi, data)

                zout.writestr(_make_zipinfo("docProps/core.xml", zip_dt), new_core)
                if new_app is not None:
                    zout.writestr(_make_zipinfo("docProps/app.xml", zip_dt), new_app)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    try:
        tmp_path.replace(dst_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    fs_synced = False
    if cfg.sync_fs_timestamps:
        if cfg.mode == "edit":
            fs_c = (orig_fs_c or created_dt) if (cfg.date_mode == "keep" or cfg.keep_original_created) else created_dt
            fs_m = (orig_fs_m or modified_dt) if cfg.date_mode == "keep" else modified_dt
            if fs_c and fs_m:
                fs_synced = set_file_times(dst_path, fs_c, fs_m)
        elif cfg.strip_reset_dates:
            fs_synced = set_file_times(dst_path, now_local, now_local)
        elif orig_fs_c and orig_fs_m:
            fs_synced = set_file_times(dst_path, orig_fs_c, orig_fs_m)

    if ext == ".docx":
        vol = f"{words} words"
    elif ext == ".pptx":
        vol = f"{slides} slides, {words} words"
    else:
        vol = f"{sheets} sheets, {cells} cells"

    c_disp = created_dt.strftime("%Y-%m-%d %H:%M") if created_dt else "-"
    m_disp = modified_dt.strftime("%Y-%m-%d %H:%M") if modified_dt else "-"

    return ProcessResult(
        source=src_path,
        output=dst_path,
        mode=cfg.mode,
        volume_summary=vol,
        author=creator,
        created_local=c_disp,
        modified_local=m_disp,
        total_minutes=total_minutes if ext != ".xlsx" else None,
        revisions=revisions,
        fs_synced=fs_synced,
    )
