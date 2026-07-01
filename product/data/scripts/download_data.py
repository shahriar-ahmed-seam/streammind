"""
Download and prepare the MovieLens 1M dataset.
Creates structured directories and validates data integrity.
"""

import os
import io
import zipfile
import hashlib
import logging
from pathlib import Path

import requests
from tqdm import tqdm

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# ─── Configuration ────────────────────────────────────────────────────────────

MOVIELENS_1M_URL = "https://files.grouplens.org/datasets/movielens/ml-1m.zip"
MOVIELENS_1M_MD5 = "c4d9eecfca2ab87c1945afe126590906"  # verified MD5

DATA_DIR = Path(__file__).parent.parent / "datasets"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"


def _md5(path: Path, chunk_size: int = 8192) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def download_movielens(url: str = MOVIELENS_1M_URL, dest_dir: Path = RAW_DIR) -> Path:
    """Download MovieLens 1M zip with progress bar and checksum validation."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / "ml-1m.zip"

    if zip_path.exists():
        logger.info("Archive already exists at %s — verifying checksum…", zip_path)
        if _md5(zip_path) == MOVIELENS_1M_MD5:
            logger.info("Checksum OK — skipping download.")
            return zip_path
        logger.warning("Checksum mismatch — re-downloading.")
        zip_path.unlink()

    logger.info("Downloading MovieLens 1M from %s …", url)
    response = requests.get(url, stream=True, timeout=60)
    response.raise_for_status()

    total = int(response.headers.get("content-length", 0))
    with open(zip_path, "wb") as f, tqdm(
        total=total, unit="B", unit_scale=True, desc="Downloading"
    ) as bar:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
            bar.update(len(chunk))

    logger.info("Download complete: %s", zip_path)
    return zip_path


def extract_movielens(zip_path: Path, dest_dir: Path = RAW_DIR) -> Path:
    """Extract MovieLens zip archive."""
    extracted_dir = dest_dir / "ml-1m"
    if extracted_dir.exists():
        logger.info("Already extracted at %s", extracted_dir)
        return extracted_dir

    logger.info("Extracting %s …", zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest_dir)

    logger.info("Extraction complete: %s", extracted_dir)
    return extracted_dir


def create_init_sql(dest_dir: Path = DATA_DIR.parent / "scripts") -> None:
    """Generate PostgreSQL init script for the database schema."""
    sql = """
-- StreamMind Ultra – Database Schema
CREATE TABLE IF NOT EXISTS users (
    user_id     VARCHAR(64) PRIMARY KEY,
    age         INT,
    gender      VARCHAR(1),
    occupation  VARCHAR(64),
    zip_code    VARCHAR(16),
    created_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS movies (
    movie_id    VARCHAR(64) PRIMARY KEY,
    title       VARCHAR(512) NOT NULL,
    genres      TEXT[],
    year        INT,
    created_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS interactions (
    id          BIGSERIAL PRIMARY KEY,
    user_id     VARCHAR(64) REFERENCES users(user_id),
    movie_id    VARCHAR(64) REFERENCES movies(movie_id),
    event_type  VARCHAR(32) NOT NULL,
    rating      FLOAT,
    timestamp   TIMESTAMP NOT NULL,
    session_id  VARCHAR(64),
    created_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS recommendations_log (
    id              BIGSERIAL PRIMARY KEY,
    user_id         VARCHAR(64),
    movie_ids       TEXT[],
    model_variant   VARCHAR(64),
    latency_ms      FLOAT,
    created_at      TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ab_experiments (
    id              BIGSERIAL PRIMARY KEY,
    experiment_name VARCHAR(128) UNIQUE NOT NULL,
    variants        JSONB,
    traffic_split   JSONB,
    status          VARCHAR(32) DEFAULT 'active',
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_interactions_user    ON interactions(user_id);
CREATE INDEX IF NOT EXISTS idx_interactions_movie   ON interactions(movie_id);
CREATE INDEX IF NOT EXISTS idx_interactions_ts      ON interactions(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_recs_log_user        ON recommendations_log(user_id);
"""
    out_path = dest_dir / "init_db.sql"
    out_path.write_text(sql.strip())
    logger.info("Generated DB init script: %s", out_path)


def verify_files(extracted_dir: Path) -> None:
    """Verify required MovieLens files exist."""
    required = ["ratings.dat", "movies.dat", "users.dat"]
    missing = [f for f in required if not (extracted_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing MovieLens files: {missing}")
    logger.info("All required files present: %s", required)


def main() -> None:
    logger.info("=== StreamMind Ultra – Data Download ===")
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    zip_path = download_movielens()
    extracted_dir = extract_movielens(zip_path)
    verify_files(extracted_dir)
    create_init_sql()

    logger.info("=== Dataset ready at %s ===", extracted_dir)


if __name__ == "__main__":
    main()
