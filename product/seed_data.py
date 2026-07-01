"""
Seed script — populates Redis with sample movie data and builds a FAISS index
so the StreamMind UI shows recommendations immediately.

Run inside the recommendation container:
  docker exec streammind-recommendation python /app/seed_data.py
"""
import json
import os
import sys
import random
import numpy as np

# ── Movie catalogue (100 popular films) ──────────────────────────────────────
MOVIES = [
    {"id": "1", "title": "The Shawshank Redemption", "year": 1994, "genres": ["Drama"]},
    {"id": "2", "title": "The Godfather", "year": 1972, "genres": ["Crime", "Drama"]},
    {"id": "3", "title": "The Dark Knight", "year": 2008, "genres": ["Action", "Thriller"]},
    {"id": "4", "title": "12 Angry Men", "year": 1957, "genres": ["Drama", "Thriller"]},
    {"id": "5", "title": "Schindler's List", "year": 1993, "genres": ["Biography", "Drama"]},
    {"id": "6", "title": "The Lord of the Rings: The Return of the King", "year": 2003, "genres": ["Action", "Adventure"]},
    {"id": "7", "title": "Pulp Fiction", "year": 1994, "genres": ["Crime", "Drama"]},
    {"id": "8", "title": "The Good, the Bad and the Ugly", "year": 1966, "genres": ["Western"]},
    {"id": "9", "title": "Forrest Gump", "year": 1994, "genres": ["Drama", "Romance"]},
    {"id": "10", "title": "Inception", "year": 2010, "genres": ["Action", "Sci-Fi"]},
    {"id": "11", "title": "The Matrix", "year": 1999, "genres": ["Action", "Sci-Fi"]},
    {"id": "12", "title": "Goodfellas", "year": 1990, "genres": ["Biography", "Crime"]},
    {"id": "13", "title": "One Flew Over the Cuckoo's Nest", "year": 1975, "genres": ["Drama"]},
    {"id": "14", "title": "Se7en", "year": 1995, "genres": ["Crime", "Thriller"]},
    {"id": "15", "title": "It's a Wonderful Life", "year": 1946, "genres": ["Drama", "Romance"]},
    {"id": "16", "title": "The Silence of the Lambs", "year": 1991, "genres": ["Crime", "Thriller"]},
    {"id": "17", "title": "Interstellar", "year": 2014, "genres": ["Adventure", "Sci-Fi"]},
    {"id": "18", "title": "Saving Private Ryan", "year": 1998, "genres": ["Drama", "War"]},
    {"id": "19", "title": "The Green Mile", "year": 1999, "genres": ["Drama", "Fantasy"]},
    {"id": "20", "title": "Avengers: Endgame", "year": 2019, "genres": ["Action", "Adventure"]},
    {"id": "21", "title": "Parasite", "year": 2019, "genres": ["Drama", "Thriller"]},
    {"id": "22", "title": "Whiplash", "year": 2014, "genres": ["Drama", "Music"]},
    {"id": "23", "title": "The Prestige", "year": 2006, "genres": ["Drama", "Mystery"]},
    {"id": "24", "title": "Gladiator", "year": 2000, "genres": ["Action", "Drama"]},
    {"id": "25", "title": "The Lion King", "year": 1994, "genres": ["Animation", "Drama"]},
    {"id": "26", "title": "Spirited Away", "year": 2001, "genres": ["Animation", "Adventure"]},
    {"id": "27", "title": "The Pianist", "year": 2002, "genres": ["Biography", "Drama"]},
    {"id": "28", "title": "Inglourious Basterds", "year": 2009, "genres": ["Adventure", "Drama"]},
    {"id": "29", "title": "Dune", "year": 2021, "genres": ["Adventure", "Sci-Fi"]},
    {"id": "30", "title": "Everything Everywhere All at Once", "year": 2022, "genres": ["Action", "Comedy"]},
    {"id": "31", "title": "The Departed", "year": 2006, "genres": ["Crime", "Drama"]},
    {"id": "32", "title": "Memento", "year": 2000, "genres": ["Mystery", "Thriller"]},
    {"id": "33", "title": "Apocalypse Now", "year": 1979, "genres": ["Drama", "War"]},
    {"id": "34", "title": "The Usual Suspects", "year": 1995, "genres": ["Crime", "Thriller"]},
    {"id": "35", "title": "Rear Window", "year": 1954, "genres": ["Mystery", "Thriller"]},
    {"id": "36", "title": "Django Unchained", "year": 2012, "genres": ["Drama", "Western"]},
    {"id": "37", "title": "The Wolf of Wall Street", "year": 2013, "genres": ["Biography", "Drama"]},
    {"id": "38", "title": "Blade Runner 2049", "year": 2017, "genres": ["Drama", "Sci-Fi"]},
    {"id": "39", "title": "Up", "year": 2009, "genres": ["Animation", "Adventure"]},
    {"id": "40", "title": "WALL-E", "year": 2008, "genres": ["Animation", "Sci-Fi"]},
    {"id": "41", "title": "The Truman Show", "year": 1998, "genres": ["Drama", "Sci-Fi"]},
    {"id": "42", "title": "Eternal Sunshine of the Spotless Mind", "year": 2004, "genres": ["Drama", "Romance"]},
    {"id": "43", "title": "No Country for Old Men", "year": 2007, "genres": ["Crime", "Drama"]},
    {"id": "44", "title": "Oldboy", "year": 2003, "genres": ["Action", "Mystery"]},
    {"id": "45", "title": "A Beautiful Mind", "year": 2001, "genres": ["Biography", "Drama"]},
    {"id": "46", "title": "The Grand Budapest Hotel", "year": 2014, "genres": ["Comedy", "Drama"]},
    {"id": "47", "title": "Mad Max: Fury Road", "year": 2015, "genres": ["Action", "Adventure"]},
    {"id": "48", "title": "Joker", "year": 2019, "genres": ["Crime", "Drama"]},
    {"id": "49", "title": "The Social Network", "year": 2010, "genres": ["Biography", "Drama"]},
    {"id": "50", "title": "Get Out", "year": 2017, "genres": ["Horror", "Thriller"]},
    {"id": "51", "title": "2001: A Space Odyssey", "year": 1968, "genres": ["Mystery", "Sci-Fi"]},
    {"id": "52", "title": "Full Metal Jacket", "year": 1987, "genres": ["Drama", "War"]},
    {"id": "53", "title": "A Clockwork Orange", "year": 1971, "genres": ["Crime", "Sci-Fi"]},
    {"id": "54", "title": "There Will Be Blood", "year": 2007, "genres": ["Drama"]},
    {"id": "55", "title": "Pan's Labyrinth", "year": 2006, "genres": ["Drama", "Fantasy"]},
    {"id": "56", "title": "Mulholland Drive", "year": 2001, "genres": ["Drama", "Mystery"]},
    {"id": "57", "title": "The Shining", "year": 1980, "genres": ["Horror"]},
    {"id": "58", "title": "Alien", "year": 1979, "genres": ["Horror", "Sci-Fi"]},
    {"id": "59", "title": "Terminator 2: Judgment Day", "year": 1991, "genres": ["Action", "Sci-Fi"]},
    {"id": "60", "title": "Jurassic Park", "year": 1993, "genres": ["Action", "Adventure"]},
    {"id": "61", "title": "Heat", "year": 1995, "genres": ["Action", "Crime"]},
    {"id": "62", "title": "Nightcrawler", "year": 2014, "genres": ["Crime", "Thriller"]},
    {"id": "63", "title": "Prisoners", "year": 2013, "genres": ["Crime", "Drama"]},
    {"id": "64", "title": "Gone Girl", "year": 2014, "genres": ["Mystery", "Thriller"]},
    {"id": "65", "title": "Black Swan", "year": 2010, "genres": ["Drama", "Thriller"]},
    {"id": "66", "title": "The Revenant", "year": 2015, "genres": ["Adventure", "Drama"]},
    {"id": "67", "title": "Arrival", "year": 2016, "genres": ["Drama", "Sci-Fi"]},
    {"id": "68", "title": "Ex Machina", "year": 2014, "genres": ["Drama", "Sci-Fi"]},
    {"id": "69", "title": "Her", "year": 2013, "genres": ["Drama", "Romance", "Sci-Fi"]},
    {"id": "70", "title": "The Big Short", "year": 2015, "genres": ["Biography", "Comedy"]},
    {"id": "71", "title": "Moonlight", "year": 2016, "genres": ["Drama"]},
    {"id": "72", "title": "La La Land", "year": 2016, "genres": ["Drama", "Music", "Romance"]},
    {"id": "73", "title": "Get Out", "year": 2017, "genres": ["Horror", "Thriller"]},
    {"id": "74", "title": "Hereditary", "year": 2018, "genres": ["Drama", "Horror"]},
    {"id": "75", "title": "Midsommar", "year": 2019, "genres": ["Drama", "Horror"]},
    {"id": "76", "title": "The Lighthouse", "year": 2019, "genres": ["Drama", "Horror"]},
    {"id": "77", "title": "Tenet", "year": 2020, "genres": ["Action", "Sci-Fi"]},
    {"id": "78", "title": "The Father", "year": 2020, "genres": ["Drama"]},
    {"id": "79", "title": "Promising Young Woman", "year": 2020, "genres": ["Crime", "Drama"]},
    {"id": "80", "title": "Nomadland", "year": 2020, "genres": ["Drama"]},
    {"id": "81", "title": "The Power of the Dog", "year": 2021, "genres": ["Drama", "Western"]},
    {"id": "82", "title": "Drive My Car", "year": 2021, "genres": ["Drama"]},
    {"id": "83", "title": "Spencer", "year": 2021, "genres": ["Biography", "Drama"]},
    {"id": "84", "title": "The Batman", "year": 2022, "genres": ["Action", "Crime"]},
    {"id": "85", "title": "Top Gun: Maverick", "year": 2022, "genres": ["Action", "Drama"]},
    {"id": "86", "title": "Oppenheimer", "year": 2023, "genres": ["Biography", "Drama"]},
    {"id": "87", "title": "Barbie", "year": 2023, "genres": ["Adventure", "Comedy"]},
    {"id": "88", "title": "Killers of the Flower Moon", "year": 2023, "genres": ["Crime", "Drama"]},
    {"id": "89", "title": "Poor Things", "year": 2023, "genres": ["Comedy", "Drama"]},
    {"id": "90", "title": "Anatomy of a Fall", "year": 2023, "genres": ["Drama", "Thriller"]},
    {"id": "91", "title": "Past Lives", "year": 2023, "genres": ["Drama", "Romance"]},
    {"id": "92", "title": "The Zone of Interest", "year": 2023, "genres": ["Drama", "History"]},
    {"id": "93", "title": "American Fiction", "year": 2023, "genres": ["Comedy", "Drama"]},
    {"id": "94", "title": "Saltburn", "year": 2023, "genres": ["Drama", "Thriller"]},
    {"id": "95", "title": "May December", "year": 2023, "genres": ["Drama"]},
    {"id": "96", "title": "Priscilla", "year": 2023, "genres": ["Biography", "Drama"]},
    {"id": "97", "title": "Society of the Snow", "year": 2023, "genres": ["Adventure", "Drama"]},
    {"id": "98", "title": "Maestro", "year": 2023, "genres": ["Biography", "Drama"]},
    {"id": "99", "title": "The Holdovers", "year": 2023, "genres": ["Comedy", "Drama"]},
    {"id": "100", "title": "Monster", "year": 2023, "genres": ["Drama"]},
]

EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "128"))
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
FAISS_INDEX_PATH = os.getenv("FAISS_INDEX_PATH", "/app/data/faiss")

def main():
    import redis as redis_lib
    from pathlib import Path

    # Ensure project root is importable inside the container
    sys.path.insert(0, "/app")
    from src.vector_search.faiss_index import FAISSIndex

    print(f"Connecting to Redis at {REDIS_HOST}:{REDIS_PORT}...")
    r = redis_lib.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=False)
    r.ping()
    print("Redis connected.")

    rng = random.Random(42)
    np_rng = np.random.default_rng(42)

    # ── 1. Seed item features + trending scores ───────────────────────────────
    pipe = r.pipeline()
    for movie in MOVIES:
        mid = movie["id"]
        popularity = rng.uniform(0.3, 1.0)
        avg_rating = round(rng.uniform(3.0, 5.0), 2)
        pipe.hset(f"item:{mid}:features", mapping={
            "movie_popularity_score": str(popularity),
            "movie_avg_rating": str(avg_rating),
            "movie_num_ratings": str(rng.randint(1000, 500000)),
            "movie_genre_primary": movie["genres"][0],
        })
        # Trending score — recent movies rank higher
        trending_score = popularity * 100 + (movie["year"] - 1940)
        pipe.zadd("trending:movies", {mid: trending_score})

    pipe.expire("trending:movies", 86400)
    pipe.execute()
    print(f"Seeded {len(MOVIES)} movies into Redis (features + trending).")

    # ── 2. Build FAISS index using FAISSIndex (HNSW, matches recommender) ────
    faiss_dir = Path(FAISS_INDEX_PATH)
    faiss_dir.mkdir(parents=True, exist_ok=True)

    embeddings = np_rng.standard_normal((len(MOVIES), EMBEDDING_DIM)).astype("float32")
    # Normalize for cosine similarity via inner product
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    embeddings /= norms + 1e-8

    entity_ids = [m["id"] for m in MOVIES]

    fi = FAISSIndex(embedding_dim=EMBEDDING_DIM, index_type="HNSW")
    fi.build(embeddings, entity_ids)
    fi.save(faiss_dir)

    print(f"FAISS index built: {fi.index.ntotal} items -> {faiss_dir}")

    # ── 3. Seed sample user embeddings so warm-start works ───────────────────
    for uid in range(1, 21):
        emb = np_rng.standard_normal(EMBEDDING_DIM).astype("float32")
        emb /= np.linalg.norm(emb)
        r.set(f"user:{uid}:embedding", emb.tobytes(), ex=86400 * 7)
    print("Seeded embeddings for users 1-20.")

    print("\n✓ Done! Restart the recommendation service to reload the index:")
    print("  docker restart streammind-recommendation")

if __name__ == "__main__":
    main()
