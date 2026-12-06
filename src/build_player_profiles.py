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
import re
import sqlite3
import time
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
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
QLEVER_ENDPOINT = "https://qlever.cs.uni-freiburg.de/api/wikidata"
WDQS_ENDPOINT = "https://query.wikidata.org/sparql"
CRICINFO_PROPERTY = "P2697"  # Cricinfo player ID
IMAGE_PROPERTY = "P18"  # image
IMAGE_WIDTH = 400

PROFILE_COLUMNS = [
    "player_key",
    "full_name",
    "short_name",
    "display_name",
    "image_url",
    "image_credit_url",
    "image_license",
    "source",
]

# API batching limits.
QID_BATCH = 120
ENTITY_BATCH = 50
IMAGE_BATCH = 50

# Politeness delays, in seconds.
QLERVER_DELAY = 0.6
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
        time.sleep(QLERVER_DELAY)
    return cache


# ---------------------------------------------------------------------------
# Wikidata entities and Commons images
# ---------------------------------------------------------------------------


def _extract_entity(entity: dict) -> dict[str, str]:
    """Pull the English label and first P18 image from a Wikidata entity."""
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
    return {"label": label or "", "image": image}


def resolve_entities(
    session: requests.Session,
    qids: Iterable[str],
    refresh: bool = False,
) -> dict[str, dict[str, str]]:
    """Fetch English labels and P18 images for Wikidata items in batches."""
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "wikidata_entities.json"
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
                "props": "labels|claims",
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
    cache_path = config.PLAYER_PROFILE_CACHE_DIR / "commons_images.json"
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
            }
        _save_cache(cache_path, cache)
        time.sleep(COMMONS_DELAY)
    return cache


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
    """Build the final profile table with documented fallbacks."""
    session = _session()
    identities = build_identity_table(session, refresh=refresh)
    if limit:
        identities = identities.sort_values("deliveries", ascending=False).head(limit)

    qids: dict[str, str] = {}
    entities: dict[str, dict[str, str]] = {}
    images: dict[str, dict[str, str]] = {}
    if not offline:
        qids = resolve_qids(session, identities["cricinfo_id"], refresh=refresh)
        entities = resolve_entities(session, qids.values(), refresh=refresh)
        filenames = [
            entities[qid]["image"]
            for qid in qids.values()
            if qid in entities and entities[qid].get("image")
        ]
        images = resolve_images(session, filenames, refresh=refresh)
    else:
        qids = _load_cache(config.PLAYER_PROFILE_CACHE_DIR / "wikidata_qids.json")
        entities = _load_cache(config.PLAYER_PROFILE_CACHE_DIR / "wikidata_entities.json")
        images = _load_cache(config.PLAYER_PROFILE_CACHE_DIR / "commons_images.json")

    overrides = load_overrides()
    override_map = (
        overrides.set_index("player_key").to_dict("index") if not overrides.empty else {}
    )

    rows: list[dict[str, str]] = []
    for row in identities.itertuples(index=False):
        key = str(row.player_key)
        short_name = key
        cricinfo_id = str(getattr(row, "cricinfo_id", "") or "")
        qid = qids.get(cricinfo_id, "")
        entity = entities.get(qid, {})
        wikidata_name = str(entity.get("label", "") or "").strip()
        cricsheet_name = str(getattr(row, "cricsheet_name", "") or "").strip()

        full_name = wikidata_name or cricsheet_name or short_name
        source = "wikidata" if wikidata_name else ("cricsheet" if cricsheet_name else "short_name")

        image = entities.get(qid, {}).get("image", "") if qid else ""
        image_info = images.get(image, {})
        image_url = str(image_info.get("url", "") or "")
        image_credit = str(image_info.get("credit_url", "") or "")
        license_name = str(image_info.get("license", "") or "")

        manual = override_map.get(key, {})
        if manual.get("full_name"):
            full_name = str(manual["full_name"]).strip()
            source = "override"
        if manual.get("image_url"):
            image_url = str(manual["image_url"]).strip()
            image_credit = str(manual.get("image_credit_url", "") or "")
            source = "override"

        rows.append(
            {
                "player_key": key,
                "full_name": full_name or short_name,
                "short_name": short_name,
                "display_name": full_name or short_name,
                "image_url": image_url,
                "image_credit_url": image_credit,
                "image_license": license_name,
                "source": source,
            }
        )

    profiles = pd.DataFrame(rows, columns=PROFILE_COLUMNS)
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
    """Return name and photo coverage plus the most-used unresolved players."""
    total = len(profiles)
    named = int((profiles["full_name"] != profiles["short_name"]).sum())
    photos = int((profiles["image_url"] != "").sum())
    unresolved = profiles[
        (profiles["full_name"] == profiles["short_name"])
        | (profiles["image_url"] == "")
    ].copy()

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
    unresolved = unresolved.merge(usage, on="player_key", how="left")
    unresolved["deliveries"] = unresolved["deliveries"].fillna(0).astype(int)
    top = unresolved.sort_values("deliveries", ascending=False).head(30)
    return {
        "total": total,
        "named": named,
        "photos": photos,
        "name_pct": 100.0 * named / total if total else 0.0,
        "photo_pct": 100.0 * photos / total if total else 0.0,
        "top_unresolved": top[["player_key", "full_name", "image_url", "deliveries"]],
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
        "",
        "## Sources",
        "",
        "- Cricsheet registry lines and `people.csv` for the Cricinfo player ID.",
        "- Wikidata `P2697` (Cricinfo player ID) for the item, English label, and `P18` image.",
        "- Wikimedia Commons `imageinfo` for the thumbnail URL, file page, and licence.",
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
        f"({summary['photo_pct']:.1f}%)"
    )
    print("30 most-used unresolved players:")
    print(summary["top_unresolved"].to_string(index=False))
    size_mb = config.APP_DATA_PATH.stat().st_size / (1024 * 1024)
    print(f"App database: {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
