from __future__ import annotations

import hashlib
import shutil
import urllib.request
from html.parser import HTMLParser
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin


NEMWEB_BASE = "https://nemweb.com.au"
NEMWEB_DOMAIN = "https://nemweb.com.au/"
CURRENT_DATA_PAGE_URLS = {
    "BIDDING": "Reports/Current/Bidmove_Complete/",
    "DISPATCH": "Reports/Current/Dispatch_Reports/",
}
MMSDM_MONTHLY_TABLES = {
    "DISPATCHPRICE",
    "BIDDAYOFFER_D",
    "BIDPEROFFER_D",
    "DISPATCHLOAD",
    "DISPATCHREGIONSUM",
    "DISPATCH_UNIT_SCADA",
    "DUDETAIL",
}
USER_AGENT_HEADER = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/80.0.3987.87 Safari/537.36"
    )
}


def archive_dispatchprice_url(year: int, month: int) -> str:
    return archive_table_url("DISPATCHPRICE", year, month)


def archive_table_url(table_name: str, year: int, month: int) -> str:
    table_name = table_name.upper()
    if table_name not in MMSDM_MONTHLY_TABLES:
        raise ValueError(f"Unsupported monthly MMSDM table: {table_name}")
    filename = table_archive_name(table_name, year, month)
    filename_in_url = quote(filename, safe="")
    return (
        f"{NEMWEB_BASE}/Data_Archive/Wholesale_Electricity/MMSDM/{year}/"
        f"MMSDM_{year}_{month:02d}/MMSDM_Historical_Data_SQLLoader/DATA/"
        f"{filename_in_url}"
    )


def dispatchprice_archive_name(year: int, month: int) -> str:
    return table_archive_name("DISPATCHPRICE", year, month)


def table_archive_name(table_name: str, year: int, month: int, chunk: int = 1) -> str:
    stub = table_archive_stub(table_name, year, month, chunk)
    return f"{stub}.zip"


def table_archive_stub(table_name: str, year: int, month: int, chunk: int = 1) -> str:
    yyyymm = f"{year}{month:02d}"
    if year > 2024 or (year == 2024 and month >= 8):
        return f"PUBLIC_ARCHIVE#{table_name.upper()}#FILE{chunk:02d}#{yyyymm}010000"
    return f"PUBLIC_DVD_{table_name.upper()}_{yyyymm}010000"


def dispatchprice_archive_path(cache_dir: Path, year: int, month: int) -> Path:
    return table_archive_path(cache_dir, "DISPATCHPRICE", year, month)


def table_archive_path(cache_dir: Path, table_name: str, year: int, month: int) -> Path:
    return cache_dir / table_archive_name(table_name, year, month)


def download_dispatchprice_month(cache_dir: Path, year: int, month: int, rebuild: bool = False) -> Path:
    return download_table_month(cache_dir, "DISPATCHPRICE", year, month, rebuild)


def download_table_month(cache_dir: Path, table_name: str, year: int, month: int, rebuild: bool = False) -> Path:
    path = table_archive_path(cache_dir, table_name, year, month)
    if path.exists() and not rebuild:
        return path
    return download(archive_table_url(table_name, year, month), path)


def download_table_month_chunks(
    cache_dir: Path,
    table_name: str,
    year: int,
    month: int,
    rebuild: bool = False,
    max_chunks: int = 20,
) -> list[Path]:
    paths = []
    for chunk in range(1, max_chunks + 1):
        path = cache_dir / table_archive_name(table_name, year, month, chunk)
        if path.exists() and not rebuild:
            paths.append(path)
            if "#" not in path.name:
                break
            continue
        url = archive_table_url_for_chunk(table_name, year, month, chunk)
        try:
            paths.append(download(url, path))
        except HTTPError as exc:
            if chunk == 1:
                raise
            if exc.code == 404:
                break
            raise
        except URLError:
            if chunk == 1:
                raise
            break
        if "#" not in path.name:
            break
    return paths


def download_current_bidmove(cache_dir: Path, year: int, month: str, day: str, rebuild: bool = False) -> Path:
    filename_stub = f"BIDMOVE_COMPLETE_{year}{month}{day}"
    path = cache_dir / f"{filename_stub}.zip"
    if path.exists() and not rebuild:
        return path
    page_url = urljoin(NEMWEB_DOMAIN, CURRENT_DATA_PAGE_URLS["BIDDING"])
    download_url = get_current_url(filename_stub, page_url)
    return download(download_url, path)


def download_current_dispatch_reports(
    cache_dir: Path,
    start: datetime,
    end: datetime,
    rebuild: bool = False,
) -> list[Path]:
    page_url = urljoin(NEMWEB_DOMAIN, CURRENT_DATA_PAGE_URLS["DISPATCH"])
    links = get_matching_links(page_url, "PUBLIC_DISPATCH_")
    paths = []
    for link in links:
        interval = _dispatch_report_interval(link)
        if interval is None or interval < start or interval > end:
            continue
        filename = Path(link).name
        path = cache_dir / filename
        if path.exists() and not rebuild:
            paths.append(path)
            continue
        paths.append(download(urljoin(NEMWEB_DOMAIN, link), path))
    return paths


def get_current_url(filename_stub: str, current_page_url: str) -> str:
    matching_link = get_matching_link(current_page_url, filename_stub)
    if matching_link is None:
        raise FileNotFoundError(f"{filename_stub} not found at {current_page_url}")
    return urljoin(current_page_url, matching_link)


def get_matching_links(url: str, stub_link: str) -> list[str]:
    request = urllib.request.Request(url, headers=USER_AGENT_HEADER)
    with urllib.request.urlopen(request, timeout=120) as response:
        html = response.read().decode("utf-8", errors="replace")
    parser = LinkParser()
    parser.feed(html)
    return [link for link in parser.links if link and stub_link in link]


def get_matching_link(url: str, stub_link: str) -> str | None:
    request = urllib.request.Request(url, headers=USER_AGENT_HEADER)
    with urllib.request.urlopen(request, timeout=120) as response:
        html = response.read().decode("utf-8", errors="replace")
    parser = LinkParser()
    parser.feed(html)
    for link in parser.links:
        if link and stub_link in link:
            return link
    return None


def archive_table_url_for_chunk(table_name: str, year: int, month: int, chunk: int) -> str:
    table_name = table_name.upper()
    if table_name not in MMSDM_MONTHLY_TABLES:
        raise ValueError(f"Unsupported monthly MMSDM table: {table_name}")
    filename = table_archive_name(table_name, year, month, chunk)
    filename_in_url = quote(filename, safe="")
    return (
        f"{NEMWEB_BASE}/Data_Archive/Wholesale_Electricity/MMSDM/{year}/"
        f"MMSDM_{year}_{month:02d}/MMSDM_Historical_Data_SQLLoader/DATA/"
        f"{filename_in_url}"
    )


def _dispatch_report_interval(link: str) -> datetime | None:
    match = __import__("re").search(r"PUBLIC_DISPATCH_(\d{12})_", link)
    if not match:
        return None
    return datetime.strptime(match.group(1), "%Y%m%d%H%M")


def iter_months(start: datetime, end: datetime) -> Iterator[tuple[int, int]]:
    year = start.year
    month = start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1


def download(url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url.replace("#", "%23"), headers=USER_AGENT_HEADER)
    with urllib.request.urlopen(request, timeout=120) as response:
        with destination.open("wb") as target:
            shutil.copyfileobj(response, target)
    return destination


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for name, value in attrs:
            if name.lower() == "href" and value is not None:
                self.links.append(value)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
