"""Build player display names and photos for the Streamlit app.

This is a **build-time** script, never imported by the running app. It joins
three public sources:

1. **Cricsheet registry** - the ``info,registry,people`` lines inside every
   ``*_info.csv`` match file give each short name a Cricsheet person ID.
   Cricsheet's ``people.csv`` register then maps that ID to the numeric
   Cricinfo player ID (``key_cricinfo``).
2. **Wikidata** - the Cricinfo ID is matched to a Wikidata item through the
   ``P2697`` (Cricinfo player ID) property. The item gives the full English
   label and, when available, a ``P18`` image file.
3. **Wikimedia Commons** - the ``P18`` file is resolved to a 400px thumbnail
   URL, its file page (credit link), and its licence name.

Polite access
-------------
* One descriptive ``User-Agent`` for every request.
* Batched requests (Wikidata entities and Commons files: 50 per call).
* Delays between calls, retries with exponential backoff, and ``Retry-After``
  support for HTTP 429.
* No ESPNcricinfo, IPL, Getty, or other site whose terms forbid scraping is
  contacted. Only the public Cricsheet download, Wikidata API, and Wikimedia
  Commons API are used.

The Wikidata Query Service is the documented SPARQL endpoint, but it is
currently rate-limiting aggressively during an outage. The script therefore
uses the QLever Wikidata mirror (a public Wikidata index) for the Cricinfo ID
lookup and falls back to the official query service. Names and photos are
always fetched directly from ``wikidata.org`` and ``commons.wikimedia.org``.

Outputs
-------
* ``data/players/player_profiles.csv`` - small, git-tracked.
* ``data/players/name_overrides.csv`` - optional manual corrections that win
  over every automatic source.
* ``docs/player_profiles.md`` - coverage report.
* ``player_profiles`` table in ``data/app/ipl_app.db`` - indexed for the app.

Usage
-----
    python -m src.build_player_profiles
    python -m src.build_player_profiles --refresh
    python -m src.build_player_profiles --offline --limit 50
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import random
import re
import sqlite3
import time
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests

from src import config

USER_AGENT = (
    "IPL-Analytics-Learning-Project/1.0 "
    "(educational portfolio app; contact: local developer)"
)
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
QLEVER_ENDPOINT = "https://qlever.cs.uni-freiburg.de/api/wikidata"
WDQS_ENDPOINT = "https://query.wikidata.org/sparql"
CRICINFO_PROPERTY = "P2697"  # Cricinfo player ID
IMAGE_PROPERTY = "P18"  # image
IMAGE_WIDTH = 400
PAGEIMAGE_WIDTH = 500

# Local, user-supplied photos are resized to keep the repository small. The
# resized copy is served by Streamlit's static file server from ``app/static``.
LOCAL_IMAGE_DIR = config.PLAYERS_DIR / "images"
STATIC_IMAGE_DIR = config.PROJECT_ROOT / "app" / "static" / "players"
STATIC_URL_PREFIX = "/app/static/players"
LOCAL_IMAGE_MAX_PX = 300
LOCAL_IMAGE_QUALITY = 82

PROFILE_COLUMNS = [
    "player_key",
    "full_name",
    "short_name",
    "display_name",
    "image_url",
    "image_credit_url",
    "image_license",
    "image_source",
    "image_title",
    "source",
]

# API batching limits.
QID_BATCH = 120
ENTITY_BATCH = 50
IMAGE_BATCH = 50

# Politeness delays, in seconds.
QLEVER_DELAY = 0.6
WIKIDATA_DELAY = 0.2
COMMONS_DELAY = 0.2

TAG_RE = re.compile(r"<[^>]+>")


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _session() -> requests.Session:
    """Return a requests session with the project User-Agent."""
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return session


def _get_json(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, object] | None = None,
    attempts: int = 4,
    timeout: int = 60,
) -> dict[str, object] | None:
    """GET a JSON document with retries and Retry-After support."""
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, params=params, timeout=timeout)
            if response.status_code == 429:
                wait = float(response.headers.get("Retry-After", 30))
                print(f"  rate limited, waiting {wait:.0f}s ...")
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as error:
            if attempt == attempts:
                print(f"  giving up after {attempts} attempts: {error}")
                return None
            wait = min(60, 2**attempt)
            print(f"  retry {attempt}/{attempts} in {wait}s: {error}")
            time.sleep(wait)
    return None


def _sparql(session: requests.Session, query: str, endpoint: str) -> list[dict] | None:
    """Run one SPARQL query and return its bindings."""
    data = _get_json(
        session,
        endpoint,
        params={"query": query, "format": "json"},
    )
    if not data:
        return None
    try:
        return data["results"]["bindings"]
    except (KeyError, TypeError):
        print("  unexpected SPARQL response")
        return None


# ---------------------------------------------------------------------------
# Cricsheet registry
# ---------------------------------------------------------------------------


def load_people(session: requests.Session, refresh: bool = False) -> pd.DataFrame:
    """Return Cricsheet's people register, using a local cache."""
    cache = config.PLAYER_PROFILE_CACHE_DIR / "people.csv"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if refresh or not cache.exists():
        print("Downloading Cricsheet people.csv ...")
        response = session.get(
            "https://cricsheet.org/register/people.csv", timeout=120
        )
        response.raise_for_status()
        cache.write_bytes(response.content)
    frame = pd.read_csv(cache, dtype=str).fillna("")
    if "identifier" not in frame.columns or "key_cricinfo" not in frame.columns:
        raise ValueError("Cricsheet people.csv is missing expected columns")
    return frame


def load_registry() -> pd.DataFrame:
    """Parse the registry lines from every downloaded match info file.

    Each line looks like ``info,registry,people,V Kohli,ba607b88``. Reading the
    files directly avoids needing a separate Cricsheet download.
    """
    rows: dict[str, str] = {}
    for path in sorted(config.MATCHES_DIR.glob("*_info.csv")):
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.startswith("info,registry,people,"):
                    continue
                parts = next(csv.reader([line]))
                if len(parts) == 5:
                    rows[parts[3]] = parts[4]
    if not rows:
        raise FileNotFoundError(
            f"No Cricsheet registry lines found in {config.MATCHES_DIR}. "
            "Run python -m src.download_data first."
        )
    return pd.DataFrame(
        [{"player_key": key, "identifier": value} for key, value in rows.items()]
    )


def build_identity_table(session: requests.Session, refresh: bool = False) -> pd.DataFrame:
    """Join app player names to Cricsheet identifiers and Cricinfo IDs."""
    connection = sqlite3.connect(config.APP_DATA_PATH)
    try:
        players = pd.read_sql_query(
            "SELECT player_name AS player_key FROM players ORDER BY player_name",
            connection,
        )
        usage = pd.read_sql_query(
            """
            SELECT p.player_name AS player_key,
                   COUNT(*) AS deliveries
            FROM deliveries d
            JOIN players p ON p.player_id = d.batter_id
            GROUP BY p.player_name
            """,
            connection,
        )
    finally:
        connection.close()

    people = load_people(session, refresh=refresh)
    registry = load_registry().drop_duplicates("player_key")

    identities = players.merge(registry, on="player_key", how="left")
    identities = identities.merge(
        people[["identifier", "name", "unique_name", "key_cricinfo"]],
        on="identifier",
        how="left",
    )
    identities = identities.merge(usage, on="player_key", how="left")
    identities["deliveries"] = identities["deliveries"].fillna(0).astype(int)
    identities["cricinfo_id"] = (
        identities["key_cricinfo"].fillna("").astype(str).str.strip()
    )
    identities["cricsheet_name"] = identities["unique_name"].fillna("").astype(str)
    return identities


# ---------------------------------------------------------------------------
# Cricinfo ID -> Wikidata item
# ---------------------------------------------------------------------------


def _load_cache(path: Path) -> dict:
    """Load a JSON cache file, or return an empty dict."""
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(path: Path, data: dict) -> None:
    """Write a JSON cache file atomically enough for a build script."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=0, sort_keys=True), encoding="utf-8")


def resolve_qids(
    session: requests.Session,
    cricinfo_ids: Iterable[str],
    refresh: bool = False,
) -> dict[str, str]:
    """Map Cricinfo player IDs to Wikidata QIDs.

    Uses QLever first (fast, public Wikidata mirror) and the official Wikidata
    Query Service as a fallback. Results are cached.
    """
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "wikidata_qids.json"
    cache = {} if refresh else _load_cache(cache_path)
    missing = [
        value
        for value in dict.fromkeys(cricinfo_ids)
        if value and value not in cache
    ]
    if not missing:
        return cache

    for start in range(0, len(missing), QID_BATCH):
        batch = missing[start : start + QID_BATCH]
        values = " ".join(f'"{value}"' for value in batch)
        query = (
            "PREFIX wdt: <http://www.wikidata.org/prop/direct/> "
            "SELECT ?item ?cr WHERE { "
            f"VALUES ?cr {{ {values} }} "
            f"?item wdt:{CRICINFO_PROPERTY} ?cr }}"
        )
        print(f"Resolving Wikidata QIDs ({start + 1}-{start + len(batch)}) ...")
        bindings = _sparql(session, query, QLEVER_ENDPOINT)
        if bindings is None:
            print("  QLever unavailable, trying the Wikidata Query Service ...")
            bindings = _sparql(session, query, WDQS_ENDPOINT)
        for binding in bindings or []:
            qid = binding.get("item", {}).get("value", "").rsplit("/", 1)[-1]
            cr = binding.get("cr", {}).get("value", "")
            if qid.startswith("Q") and cr:
                cache.setdefault(cr, qid)
        _save_cache(cache_path, cache)
        time.sleep(QLEVER_DELAY)
    return cache


# ---------------------------------------------------------------------------
# Wikidata entities and Commons images
# ---------------------------------------------------------------------------


def _extract_entity(entity: dict) -> dict[str, str]:
    """Pull the English label, P18 image, and enwiki sitelink from an item."""
    label = (
        entity.get("labels", {}).get("en", {}).get("value", "")
        if isinstance(entity.get("labels"), dict)
        else ""
    )
    image = ""
    for claim in entity.get("claims", {}).get(IMAGE_PROPERTY, []) or []:
        value = (
            claim.get("mainsnak", {})
            .get("datavalue", {})
            .get("value")
        )
        if isinstance(value, str) and value:
            image = value
            break
    enwiki = ""
    sitelinks = entity.get("sitelinks", {})
    if isinstance(sitelinks, dict):
        enwiki = str(sitelinks.get("enwiki", {}).get("title", "") or "")
    return {"label": label or "", "image": image, "enwiki": enwiki}


def resolve_entities(
    session: requests.Session,
    qids: Iterable[str],
    refresh: bool = False,
) -> dict[str, dict[str, str]]:
    """Fetch English labels, P18 images, and enwiki sitelinks in batches."""
    # v2 cache includes the enwiki sitelink used for Wikipedia page images.
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "wikidata_entities_v2.json"
    cache = {} if refresh else _load_cache(cache_path)
    missing = [qid for qid in dict.fromkeys(qids) if qid and qid not in cache]
    for start in range(0, len(missing), ENTITY_BATCH):
        batch = missing[start : start + ENTITY_BATCH]
        data = _get_json(
            session,
            WIKIDATA_API,
            params={
                "action": "wbgetentities",
                "ids": "|".join(batch),
                "props": "labels|claims|sitelinks",
                "sitefilter": "enwiki",
                "languages": "en",
                "format": "json",
            },
        )
        if data:
            for qid, entity in data.get("entities", {}).items():
                cache[qid] = _extract_entity(entity)
            _save_cache(cache_path, cache)
        time.sleep(WIKIDATA_DELAY)
    return cache


def _strip_html(value: str) -> str:
    """Remove the small amount of HTML Commons returns in metadata."""
    return html.unescape(TAG_RE.sub("", value or "")).strip()


def resolve_images(
    session: requests.Session,
    filenames: Iterable[str],
    refresh: bool = False,
) -> dict[str, dict[str, str]]:
    """Resolve Commons file names to thumbnail URLs, credit links, and licences."""
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "commons_images_v2.json"
    cache = {} if refresh else _load_cache(cache_path)
    missing = [
        name for name in dict.fromkeys(filenames) if name and name not in cache
    ]
    for start in range(0, len(missing), IMAGE_BATCH):
        batch = missing[start : start + IMAGE_BATCH]
        data = _get_json(
            session,
            COMMONS_API,
            params={
                "action": "query",
                "titles": "|".join(f"File:{name}" for name in batch),
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": str(IMAGE_WIDTH),
                "format": "json",
            },
        )
        if not data:
            continue
        pages = data.get("query", {}).get("pages", {})
        for page in pages.values():
            title = str(page.get("title", "")).removeprefix("File:")
            if not title:
                continue
            info = (page.get("imageinfo") or [{}])[0]
            metadata = info.get("extmetadata", {}) or {}
            thumb = str(info.get("thumburl", "") or "").split("?")[0]
            url = thumb or str(info.get("url", "") or "")
            cache[title] = {
                "url": url,
                "credit_url": str(info.get("descriptionurl", "") or ""),
                "license": _strip_html(
                    metadata.get("LicenseShortName", {}).get("value", "")
                ),
                "license_url": _strip_html(
                    metadata.get("LicenseUrl", {}).get("value", "")
                ),
                "description": _strip_html(
                    metadata.get("ImageDescription", {}).get("value", "")
                ),
                "object_name": _strip_html(
                    metadata.get("ObjectName", {}).get("value", "")
                ),
                "mime": str(info.get("mime", "") or ""),
            }
        _save_cache(cache_path, cache)
        time.sleep(COMMONS_DELAY)
    return cache


# ---------------------------------------------------------------------------
# Wikipedia, Commons search, local images, and URL validation
# ---------------------------------------------------------------------------

CRICKET_TERMS = (
    "cricket",
    "cricketer",
    "ipl",
    "indian premier league",
    "batsman",
    "batter",
    "bowler",
    "wicketkeeper",
    "wicket keeper",
    "all rounder",
    "all-rounder",
    "ranji trophy",
)
NON_FREE_TERMS = (
    "fair use",
    "fair-use",
    "non-free",
    "nonfree",
    "all rights reserved",
    "copyright",
    "no license",
    "unknown",
)


def _normalise_text(value: str) -> str:
    """Lowercase text, strip accents, and keep only letters and digits."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _name_in(full_name: str, *texts: str) -> bool:
    """Return True when every token of the full name appears in the text."""
    needle = _normalise_text(full_name)
    if not needle:
        return False
    haystack = _normalise_text(" ".join(str(text or "") for text in texts))
    return all(token in haystack for token in needle.split())


def _has_cricket_signal(*texts: str) -> bool:
    """Return True when the text clearly describes a cricketer."""
    haystack = _normalise_text(" ".join(str(text or "") for text in texts))
    return any(_normalise_text(term) in haystack for term in CRICKET_TERMS)


def _is_free_license(license_name: str) -> bool:
    """Reject missing, fair-use, and non-free licence labels."""
    label = (license_name or "").casefold()
    if not label:
        return False
    return not any(term in label for term in NON_FREE_TERMS)


def resolve_wikipedia_images(
    session: requests.Session,
    titles: Iterable[str],
    refresh: bool = False,
) -> dict[str, dict[str, str]]:
    """Resolve enwiki article titles to their lead image through pageimages."""
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "wikipedia_pageimages.json"
    cache = {} if refresh else _load_cache(cache_path)
    missing = [
        title for title in dict.fromkeys(titles) if title and title not in cache
    ]

    for start in range(0, len(missing), ENTITY_BATCH):
        batch = missing[start : start + ENTITY_BATCH]
        data = _get_json(
            session,
            WIKIPEDIA_API,
            params={
                "action": "query",
                "titles": "|".join(batch),
                "prop": "pageimages",
                "piprop": "thumbnail|name",
                "pithumbsize": str(PAGEIMAGE_WIDTH),
                "redirects": "1",
                "format": "json",
            },
        )
        if not data:
            continue
        query = data.get("query", {})
        alias: dict[str, str] = {}
        for key in ("normalized", "redirects"):
            for item in query.get(key, []) or []:
                alias[str(item.get("from", ""))] = str(item.get("to", ""))
        pages = {
            str(page.get("title", "")): page
            for page in query.get("pages", {}).values()
        }

        def resolve(title: str) -> str:
            seen: set[str] = set()
            while title in alias and title not in seen:
                seen.add(title)
                title = alias[title]
            return title

        for requested in batch:
            actual = resolve(requested)
            page = pages.get(actual) or pages.get(requested) or {}
            article_title = str(page.get("title", "") or actual)
            cache[requested] = {
                "url": str((page.get("thumbnail") or {}).get("source", "") or ""),
                "file": str(page.get("pageimage", "") or ""),
                "article_url": (
                    "https://en.wikipedia.org/wiki/"
                    + urllib.parse.quote(article_title.replace(" ", "_"))
                ),
            }
        _save_cache(cache_path, cache)
        time.sleep(WIKIDATA_DELAY)
    return cache


def search_commons_images(
    session: requests.Session,
    players: dict[str, tuple[str, str]],
    refresh: bool = False,
) -> dict[str, list[str]]:
    """Search Commons files by full name and keep candidate file titles.

    The search is deliberately broad here; the strict name, cricketer, and
    licence checks happen when candidates are resolved with ``imageinfo``.
    """
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "commons_search.json"
    cache: dict[str, list[str]] = {} if refresh else _load_cache(cache_path)
    for player_key, (full_name, _cricinfo_id) in players.items():
        if player_key in cache:
            continue
        data = _get_json(
            session,
            COMMONS_API,
            params={
                "action": "query",
                "list": "search",
                "srsearch": f'"{full_name}" cricketer',
                "srnamespace": "6",
                "srlimit": "12",
                "format": "json",
            },
        )
        results = (data or {}).get("query", {}).get("search", []) or []
        cache[player_key] = [
            str(item.get("title", "")).removeprefix("File:")
            for item in results
            if item.get("title")
        ]
        _save_cache(cache_path, cache)
        time.sleep(WIKIDATA_DELAY)
    return cache


def validate_image_url(
    session: requests.Session,
    url: str,
    refresh: bool = False,
) -> bool:
    """Return True only for a live image URL that can be hotlinked."""
    if not url:
        return False
    if url.startswith(STATIC_URL_PREFIX):
        return (STATIC_IMAGE_DIR / url.rsplit("/", 1)[-1]).exists()

    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "validated_image_urls.json"
    cache = _load_cache(cache_path)
    if not refresh and url in cache:
        return bool(cache[url].get("ok"))

    ok = False
    status: int | None = None
    content_type = ""
    try:
        response = session.head(
            url,
            timeout=30,
            allow_redirects=True,
            headers={"Accept": "image/*,*/*"},
        )
        status = response.status_code
        content_type = response.headers.get("Content-Type", "")
        if status in {403, 405} or not content_type:
            response = session.get(
                url,
                timeout=30,
                allow_redirects=True,
                stream=True,
                headers={"Accept": "image/*,*/*"},
            )
            status = response.status_code
            content_type = response.headers.get("Content-Type", "")
            response.close()
        ok = status < 400 and content_type.startswith("image/")
    except requests.RequestException as error:
        print(f"  image check failed: {error}")

    cache[url] = {"ok": ok, "status": status, "content_type": content_type}
    _save_cache(cache_path, cache)
    time.sleep(COMMONS_DELAY)
    return ok


def _safe_image_stem(player_key: str) -> str:
    """Turn a player key into a safe file name."""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", player_key.strip())
    return stem.strip("._") or "player"


def find_local_image(player_key: str) -> Path | None:
    """Return a user-supplied local image for a player, if one exists."""
    stem = _safe_image_stem(player_key)
    for extension in (".jpg", ".jpeg", ".png", ".webp"):
        for name in (f"{player_key}{extension}", f"{stem}{extension}"):
            path = LOCAL_IMAGE_DIR / name
            if path.exists():
                return path
    return None


def publish_local_image(source: Path, player_key: str) -> str:
    """Resize a local image to <=300 px, copy it to app/static, and return its URL."""
    from PIL import Image  # imported lazily; only needed for local overrides

    STATIC_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    target = STATIC_IMAGE_DIR / f"{_safe_image_stem(player_key)}.jpg"
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((LOCAL_IMAGE_MAX_PX, LOCAL_IMAGE_MAX_PX), Image.LANCZOS)
        image.save(target, "JPEG", quality=LOCAL_IMAGE_QUALITY, optimize=True)
    return f"{STATIC_URL_PREFIX}/{target.name}"


# ---------------------------------------------------------------------------
# Building the profile table
# ---------------------------------------------------------------------------


def load_overrides() -> pd.DataFrame:
    """Load optional manual overrides; they win over every automatic source."""
    path = config.PLAYER_NAME_OVERRIDES_PATH
    if not path.exists():
        return pd.DataFrame(columns=["player_key", "full_name", "image_url", "image_credit_url"])
    overrides = pd.read_csv(path, dtype=str).fillna("")
    if "player_key" not in overrides.columns:
        raise ValueError(f"{path} must have a player_key column")
    return overrides


def build_profiles(
    all_profiles: bool = False,
    limit: int | None = None,
    refresh: bool = False,
    offline: bool = False,
) -> pd.DataFrame:
    """Build the final profile table with documented, licence-aware fallbacks.

    Photo order per player:
    1. ``data/players/images/<player_key>.jpg|png|webp`` (local override),
    2. an image URL in ``name_overrides.csv``,
    3. Wikidata ``P18``,
    4. the Wikipedia article lead image through the enwiki sitelink,
    5. a strict Commons search by full name.

    Every remote URL is validated at build time. Search results must contain
    the full name and a cricket description, and every image must have a clear
    free licence. No non-Wikimedia source is fetched.
    """
    session = _session()
    identities = build_identity_table(session, refresh=refresh)
    if limit:
        identities = identities.sort_values("deliveries", ascending=False).head(limit)

    overrides = load_overrides()
    override_map = (
        overrides.set_index("player_key").to_dict("index") if not overrides.empty else {}
    )

    qids: dict[str, str] = {}
    entities: dict[str, dict[str, str]] = {}
    images: dict[str, dict[str, str]] = {}
    if offline:
        qids = _load_cache(config.PLAYER_PROFILE_CACHE_DIR / "wikidata_qids.json")
        entities = _load_cache(
            config.PLAYER_PROFILE_CACHE_DIR / "wikidata_entities_v2.json"
        )
        images = _load_cache(
            config.PLAYER_PROFILE_CACHE_DIR / "commons_images_v2.json"
        )
    else:
        qids = resolve_qids(session, identities["cricinfo_id"], refresh=refresh)
        entities = resolve_entities(session, qids.values(), refresh=refresh)

    # Preliminary identity fields, needed before choosing image sources.
    identities_info: list[dict[str, str]] = []
    for row in identities.itertuples(index=False):
        key = str(row.player_key)
        cricinfo_id = str(getattr(row, "cricinfo_id", "") or "")
        qid = qids.get(cricinfo_id, "")
        entity = entities.get(qid, {})
        wikidata_name = str(entity.get("label", "") or "").strip()
        cricsheet_name = str(getattr(row, "cricsheet_name", "") or "").strip()
        manual = override_map.get(key, {})
        full_name = (
            str(manual.get("full_name") or "").strip()
            or wikidata_name
            or cricsheet_name
            or key
        )
        identities_info.append(
            {
                "player_key": key,
                "short_name": key,
                "cricinfo_id": cricinfo_id,
                "qid": qid,
                "wikidata_name": wikidata_name,
                "cricsheet_name": cricsheet_name,
                "full_name": full_name,
            }
        )

    # ---- Source 3: Wikidata P18 images -------------------------------------
    p18_files = {
        item["player_key"]: str(entities.get(item["qid"], {}).get("image", "") or "")
        for item in identities_info
    }
    if not offline:
        images.update(
            resolve_images(session, [name for name in p18_files.values() if name])
        )

    p18_candidates: dict[str, dict[str, str]] = {}
    for item in identities_info:
        key = item["player_key"]
        file_name = p18_files.get(key, "")
        info = images.get(file_name, {})
        if not info:
            continue
        if not _is_free_license(info.get("license", "")):
            continue
        if not offline and not validate_image_url(session, info.get("url", "")):
            continue
        p18_candidates[key] = {
            "url": info.get("url", ""),
            "credit_url": info.get("credit_url", ""),
            "license": info.get("license", ""),
            "source": "wikidata_p18",
            "title": file_name,
        }
    photo_before = len(p18_candidates)

    # ---- Source 4: Wikipedia article lead image ----------------------------
    local_files = {
        item["player_key"]: find_local_image(item["player_key"])
        for item in identities_info
    }
    wikipedia_candidates: dict[str, dict[str, str]] = {}
    pageimage_cache: dict[str, dict[str, str]] = {}
    pageimage_files: dict[str, str] = {}
    if not offline:
        titles = [
            str(entities.get(item["qid"], {}).get("enwiki", "") or "")
            for item in identities_info
            if item["player_key"] not in p18_candidates
            and not local_files.get(item["player_key"])
            and not override_map.get(item["player_key"], {}).get("image_url")
        ]
        pageimage_cache = resolve_wikipedia_images(
            session, [title for title in titles if title], refresh=refresh
        )
        for item in identities_info:
            key = item["player_key"]
            title = str(entities.get(item["qid"], {}).get("enwiki", "") or "")
            result = pageimage_cache.get(title, {})
            file_name = str(result.get("file", "") or "")
            if file_name:
                pageimage_files[key] = file_name
        images.update(resolve_images(session, pageimage_files.values()))
    else:
        pageimage_cache = _load_cache(
            config.PLAYER_PROFILE_CACHE_DIR / "wikipedia_pageimages.json"
        )

    for item in identities_info:
        key = item["player_key"]
        if key in p18_candidates or local_files.get(key):
            continue
        title = str(entities.get(item["qid"], {}).get("enwiki", "") or "")
        result = pageimage_cache.get(title, {})
        file_name = pageimage_files.get(key, "") or str(result.get("file", "") or "")
        info = images.get(file_name, {})
        if not info or not _is_free_license(info.get("license", "")):
            continue
        if not offline and not validate_image_url(session, info.get("url", "")):
            continue
        # The enwiki sitelink is a strong identity match. Still require either
        # the full name or a cricket description in the file metadata.
        evidence = (
            file_name,
            info.get("description", ""),
            info.get("object_name", ""),
        )
        if not (_name_in(item["full_name"], *evidence) or _has_cricket_signal(*evidence)):
            continue
        wikipedia_candidates[key] = {
            "url": info.get("url", ""),
            "credit_url": info.get("credit_url", "")
            or str(result.get("article_url", "") or ""),
            "license": info.get("license", ""),
            "source": "wikipedia_pageimage",
            "title": file_name,
        }

    # ---- Source 5: strict Commons search by full name ----------------------
    pending = {
        item["player_key"]: (item["full_name"], item["cricinfo_id"])
        for item in identities_info
        if item["player_key"] not in p18_candidates
        and item["player_key"] not in wikipedia_candidates
        and not local_files.get(item["player_key"])
        and not override_map.get(item["player_key"], {}).get("image_url")
    }
    search_cache: dict[str, list[str]] = {}
    search_candidates: dict[str, dict[str, str]] = {}
    if not offline and pending:
        search_cache = search_commons_images(session, pending, refresh=refresh)
        search_files = {
            name
            for player_key in pending
            for name in search_cache.get(player_key, [])[:6]
        }
        images.update(resolve_images(session, search_files))
        for player_key, (full_name, cricinfo_id) in pending.items():
            for file_name in search_cache.get(player_key, [])[:6]:
                info = images.get(file_name, {})
                if not info or not _is_free_license(info.get("license", "")):
                    continue
                evidence = (
                    file_name,
                    info.get("description", ""),
                    info.get("object_name", ""),
                )
                # Strict match: the full name and a cricket signal are both
                # required. The Cricinfo ID is used as extra evidence when the
                # file description happens to include it.
                if not _name_in(full_name, *evidence):
                    continue
                if not _has_cricket_signal(*evidence):
                    continue
                if cricinfo_id and cricinfo_id in " ".join(evidence):
                    pass  # explicit Cricinfo ID evidence is sufficient
                if not validate_image_url(session, info.get("url", "")):
                    continue
                search_candidates[player_key] = {
                    "url": info.get("url", ""),
                    "credit_url": info.get("credit_url", ""),
                    "license": info.get("license", ""),
                    "source": "commons_search",
                    "title": file_name,
                }
                break
    elif offline:
        search_cache = _load_cache(config.PLAYER_PROFILE_CACHE_DIR / "commons_search.json")

    # ---- Assemble profiles -------------------------------------------------
    rows: list[dict[str, str]] = []
    for item in identities_info:
        key = item["player_key"]
        short_name = item["short_name"]
        full_name = item["full_name"] or short_name
        source = "wikidata" if item["wikidata_name"] else (
            "cricsheet" if item["cricsheet_name"] else "short_name"
        )

        manual = override_map.get(key, {})
        if manual.get("full_name"):
            source = "override"

        image: dict[str, str] = {}
        local_path = local_files.get(key)
        if local_path is not None:
            try:
                image = {
                    "url": publish_local_image(local_path, key),
                    "credit_url": "",
                    "license": "User-provided local image",
                    "source": "local",
                    "title": local_path.name,
                }
            except Exception as error:  # Pillow/IO problems must not stop the build
                print(f"  local image failed for {key}: {error}")

        if not image and manual.get("image_url"):
            url = str(manual["image_url"]).strip()
            if validate_image_url(session, url, refresh=refresh):
                image = {
                    "url": url,
                    "credit_url": str(manual.get("image_credit_url", "") or ""),
                    "license": str(manual.get("image_license", "") or "See credit link"),
                    "source": "manual",
                    "title": url,
                }

        if not image:
            image = (
                p18_candidates.get(key)
                or wikipedia_candidates.get(key)
                or search_candidates.get(key)
                or {}
            )

        rows.append(
            {
                "player_key": key,
                "full_name": full_name,
                "short_name": short_name,
                "display_name": full_name,
                "image_url": image.get("url", ""),
                "image_credit_url": image.get("credit_url", ""),
                "image_license": image.get("license", ""),
                "image_source": image.get("source", ""),
                "image_title": image.get("title", ""),
                "source": source,
            }
        )

    profiles = pd.DataFrame(rows, columns=PROFILE_COLUMNS)
    profiles.attrs["photo_before"] = photo_before
    if not all_profiles and limit:
        profiles = profiles.head(limit)
    return profiles.sort_values("player_key").reset_index(drop=True)


def write_profiles_csv(profiles: pd.DataFrame) -> Path:
    """Write the tracked profile CSV."""
    config.PLAYERS_DIR.mkdir(parents=True, exist_ok=True)
    profiles[PROFILE_COLUMNS].to_csv(config.PLAYER_PROFILES_PATH, index=False)
    return config.PLAYER_PROFILES_PATH


def attach_profiles(connection: sqlite3.Connection) -> int:
    """Write the profile table into an open app database connection.

    Called by this script and by ``src.build_app_data`` so rebuilding the app
    database does not lose display names and photos.
    """
    if not config.PLAYER_PROFILES_PATH.exists():
        return 0
    profiles = pd.read_csv(config.PLAYER_PROFILES_PATH, dtype=str).fillna("")
    profiles = profiles[[column for column in PROFILE_COLUMNS if column in profiles.columns]]
    profiles.to_sql("player_profiles", connection, if_exists="replace", index=False)
    connection.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_player_profiles_key
            ON player_profiles (player_key);
        CREATE INDEX IF NOT EXISTS idx_player_profiles_display
            ON player_profiles (display_name);
        """
    )
    connection.commit()
    return len(profiles)


def write_profiles_database(profiles: pd.DataFrame) -> None:
    """Write the profile table into the compact app database."""
    connection = sqlite3.connect(config.APP_DATA_PATH)
    try:
        attach_profiles(connection)
        connection.execute("VACUUM")
        connection.commit()
    finally:
        connection.close()


def coverage_summary(profiles: pd.DataFrame) -> dict[str, object]:
    """Return name/photo coverage, unresolved players, and source counts."""
    total = len(profiles)
    named = int((profiles["full_name"] != profiles["short_name"]).sum())
    photos = int((profiles["image_url"] != "").sum())
    photos_before = int(profiles.attrs.get("photo_before", photos))
    unresolved = profiles[
        (profiles["full_name"] == profiles["short_name"])
        | (profiles["image_url"] == "")
    ].copy()
    missing_photo = profiles[profiles["image_url"] == ""].copy()

    connection = sqlite3.connect(config.APP_DATA_PATH)
    try:
        usage = pd.read_sql_query(
            """
            SELECT p.player_name AS player_key, COUNT(*) AS deliveries
            FROM deliveries d
            JOIN players p ON p.player_id = d.batter_id
            GROUP BY p.player_name
            """,
            connection,
        )
    finally:
        connection.close()

    def with_usage(frame: pd.DataFrame) -> pd.DataFrame:
        frame = frame.merge(usage, on="player_key", how="left")
        frame["deliveries"] = frame["deliveries"].fillna(0).astype(int)
        return frame.sort_values("deliveries", ascending=False)

    top = with_usage(unresolved).head(30)
    top_missing = with_usage(missing_photo).head(30)
    sample = profiles.sample(min(25, total), random_state=42)[
        ["player_key", "full_name", "image_title", "image_source", "image_url"]
    ]
    sources = (
        profiles.loc[profiles["image_url"] != "", "image_source"]
        .fillna("(unknown)")
        .replace("", "(unknown)")
        .value_counts()
    )
    return {
        "total": total,
        "named": named,
        "photos": photos,
        "photos_before": photos_before,
        "name_pct": 100.0 * named / total if total else 0.0,
        "photo_pct": 100.0 * photos / total if total else 0.0,
        "photo_pct_before": (
            100.0 * photos_before / total if total else 0.0
        ),
        "top_unresolved": top[
            ["player_key", "full_name", "image_url", "deliveries"]
        ],
        "top_missing_photo": top_missing[
            ["player_key", "full_name", "deliveries"]
        ],
        "source_counts": sources,
        "sample": sample,
    }


def write_report(profiles: pd.DataFrame, summary: dict[str, object]) -> None:
    """Write a short coverage report for the docs folder."""
    lines = [
        "# Player profiles (names and photos)",
        "",
        "> Generated by `python -m src.build_player_profiles`.",
        "",
        "## Coverage",
        "",
        f"- Players: **{summary['total']:,}**",
        f"- Full names (different from the Cricsheet short name): "
        f"**{summary['named']:,} ({summary['name_pct']:.1f}%)**",
        f"- Photos: **{summary['photos']:,} ({summary['photo_pct']:.1f}%)**",
        f"- Photos before Phase 4c (Wikidata `P18` only): "
        f"**{summary['photos_before']:,} ({summary['photo_pct_before']:.1f}%)**",
        "",
        "## Photo sources",
        "",
    ]
    sources = summary.get("source_counts")
    if isinstance(sources, pd.Series) and not sources.empty:
        lines.append("| Source | Players |")
        lines.append("| --- | ---: |")
        for name, count in sources.items():
            lines.append(f"| {name} | {int(count):,} |")
    else:
        lines.append("No photos resolved.")
    lines += [
        "",
        "## Sources",
        "",
        "- Cricsheet registry lines and `people.csv` for the Cricinfo player ID.",
        "- Wikidata `P2697` (Cricinfo player ID) for the item, English label, and `P18` image.",
        "- Wikimedia Commons `imageinfo` for the thumbnail URL, file page, and licence.",
        "- The enwiki article lead image (`pageimages`) through the Wikidata sitelink.",
        "- A strict Commons file search by full name (full name + cricketer evidence + free licence).",
        "- Optional local files in `data/players/images/<player_key>.jpg|png|webp`,",
        "  resized to <=300 px and copied to `app/static/players/`.",
        "",
        "## 30 most-used players still unresolved",
        "",
        "A player is unresolved when the display name equals the short name or no",
        "photo was found. Add a row to `data/players/name_overrides.csv` to fix one.",
        "",
    ]
    top = summary.get("top_unresolved")
    if isinstance(top, pd.DataFrame) and not top.empty:
        lines.append("| Player key | Display name | Has photo | Deliveries |")
        lines.append("| --- | --- | --- | ---: |")
        for row in top.itertuples(index=False):
            lines.append(
                f"| {row.player_key} | {row.full_name} | "
                f"{'yes' if row.image_url else 'no'} | {row.deliveries:,} |"
            )
    else:
        lines.append("All players resolved.")
    lines += [
        "",
        "## 30 most-used players still without a photo",
        "",
        "| Player key | Display name | Deliveries |",
        "| --- | --- | ---: |",
    ]
    missing = summary.get("top_missing_photo")
    if isinstance(missing, pd.DataFrame) and not missing.empty:
        for row in missing.itertuples(index=False):
            lines.append(
                f"| {row.player_key} | {row.full_name} | {row.deliveries:,} |"
            )
    else:
        lines.append("| - | Every player has a photo | 0 |")
    lines += [
        "",
        "## Wrong-person check (25 random players)",
        "",
        "Eyeball full name against the image title and source. Wikimedia Commons",
        "file names usually contain the person's name; a mismatch means a bad image.",
        "",
        "| Player key | Full name | Image title | Source |",
        "| --- | --- | --- | --- |",
    ]
    sample = summary.get("sample")
    if isinstance(sample, pd.DataFrame) and not sample.empty:
        for row in sample.itertuples(index=False):
            lines.append(
                f"| {row.player_key} | {row.full_name} | "
                f"{row.image_title or '-'} | {row.image_source or '-'} |"
            )
    lines.append("")
    config.PLAYER_PROFILE_REPORT.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore API caches and download fresh registry/entity/image data.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use cached API responses only (no network calls).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Only resolve this many players (useful for a quick check).",
    )
    args = parser.parse_args()

    config.PLAYERS_DIR.mkdir(parents=True, exist_ok=True)
    config.PLAYER_PROFILE_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    profiles = build_profiles(
        limit=args.limit,
        refresh=args.refresh,
        offline=args.offline,
    )
    path = write_profiles_csv(profiles)
    write_profiles_database(profiles)
    summary = coverage_summary(profiles)
    write_report(profiles, summary)

    print(f"Wrote {path} ({len(profiles):,} players)")
    print(
        f"Full-name coverage: {summary['named']:,}/{summary['total']:,} "
        f"({summary['name_pct']:.1f}%)"
    )
    print(
        f"Photo coverage:     {summary['photos']:,}/{summary['total']:,} "
        f"({summary['photo_pct']:.1f}%) "
        f"[P18 only: {summary['photos_before']:,} "
        f"({summary['photo_pct_before']:.1f}%)]"
    )
    print("Photo sources:")
    print(summary["source_counts"].to_string())
    print("30 most-used unresolved players:")
    print(summary["top_unresolved"].to_string(index=False))
    print("30 most-used players still without a photo:")
    print(summary["top_missing_photo"].to_string(index=False))
    print("Wrong-person check (25 random players):")
    print(summary["sample"].to_string(index=False))
    size_mb = config.APP_DATA_PATH.stat().st_size / (1024 * 1024)
    print(f"App database: {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
