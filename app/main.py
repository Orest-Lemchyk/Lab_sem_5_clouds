import os
import queue
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pymysql
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "init.sql"

POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))
POOL_WAIT_SEC = float(os.getenv("DB_POOL_WAIT_SEC", "5"))


def get_conn():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


class ConnectionPool:
    def __init__(self, size: int):
        self._q: queue.LifoQueue = queue.LifoQueue(maxsize=size)
        for _ in range(size):
            self._q.put(None)

    def acquire(self):
        try:
            slot = self._q.get(timeout=POOL_WAIT_SEC)
        except queue.Empty:
            raise HTTPException(status_code=503, detail="Database pool is exhausted")
        try:
            if slot is None:
                return get_conn()
            slot.ping(reconnect=True)
            return slot
        except Exception:
            self._q.put(None)
            raise

    def release(self, conn):
        try:
            conn.rollback()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            conn = None
        self._q.put(conn)

    def close_all(self):
        while True:
            try:
                conn = self._q.get_nowait()
            except queue.Empty:
                return
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


pool: ConnectionPool | None = None


def init_schema():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'users'")
            if cur.fetchone():
                return
            for stmt in SCHEMA_PATH.read_text(encoding="utf-8").split(";"):
                if stmt.strip():
                    cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    for _ in range(10):
        try:
            init_schema()
            break
        except pymysql.err.OperationalError:
            time.sleep(3)
    else:
        raise RuntimeError("Database is not available")
    pool = ConnectionPool(POOL_SIZE)
    yield
    pool.close_all()


app = FastAPI(title="Spotify-like API", lifespan=lifespan)


def db():
    conn = pool.acquire()
    try:
        yield conn
    finally:
        pool.release(conn)


class ArtistIn(BaseModel):
    name: str = Field(max_length=100)
    last_name: str | None = Field(default=None, max_length=45)
    nickname: str | None = Field(default=None, max_length=45)
    bio: str | None = None


class AlbumIn(BaseModel):
    title: str = Field(max_length=100)
    release_year: int | None = Field(default=None, ge=1901, le=2155)
    label_id: int | None = None


class SongIn(BaseModel):
    title: str = Field(max_length=100)
    duration_sec: int = Field(gt=0)
    release_year: int | None = Field(default=None, ge=1901, le=2155)
    album_id: int | None = None
    artist_ids: list[int] = []


SONG_SELECT = """
    SELECT s.song_id, s.title, s.duration_sec, s.release_year, s.album_id,
           GROUP_CONCAT(a.name SEPARATOR ', ') AS artists
    FROM {source} s
    LEFT JOIN song_artists sa ON sa.song_id = s.song_id
    LEFT JOIN artists a ON a.artist_id = sa.artist_id
    GROUP BY s.song_id
    ORDER BY s.song_id DESC
"""


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/artists")
def list_artists(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    conn=Depends(db),
):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM artists ORDER BY artist_id LIMIT %s OFFSET %s",
            (limit, offset),
        )
        return cur.fetchall()


@app.get("/artists/{artist_id}")
def get_artist(artist_id: int, conn=Depends(db)):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM artists WHERE artist_id = %s", (artist_id,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Artist not found")
    return row


@app.post("/artists", status_code=201)
def create_artist(a: ArtistIn, conn=Depends(db)):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO artists (name, last_name, nickname, bio) VALUES (%s,%s,%s,%s)",
            (a.name, a.last_name, a.nickname, a.bio),
        )
        new_id = cur.lastrowid
    conn.commit()
    return {"artist_id": new_id}


@app.get("/albums")
def list_albums(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    conn=Depends(db),
):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM albums ORDER BY album_id LIMIT %s OFFSET %s",
            (limit, offset),
        )
        return cur.fetchall()


@app.post("/albums", status_code=201)
def create_album(a: AlbumIn, conn=Depends(db)):
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO albums (title, release_year, label_id) VALUES (%s,%s,%s)",
                (a.title, a.release_year, a.label_id),
            )
            new_id = cur.lastrowid
        conn.commit()
    except pymysql.err.IntegrityError as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {"album_id": new_id}


@app.get("/songs")
def list_songs(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    conn=Depends(db),
):
    source = "(SELECT * FROM songs ORDER BY song_id DESC LIMIT %s OFFSET %s)"
    with conn.cursor() as cur:
        cur.execute(SONG_SELECT.format(source=source), (limit, offset))
        return cur.fetchall()


@app.get("/songs/{song_id}")
def get_song(song_id: int, conn=Depends(db)):
    source = "(SELECT * FROM songs WHERE song_id = %s)"
    with conn.cursor() as cur:
        cur.execute(SONG_SELECT.format(source=source), (song_id,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Song not found")
    return row


@app.post("/songs", status_code=201)
def create_song(s: SongIn, conn=Depends(db)):
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO songs (title, duration_sec, release_year, album_id) VALUES (%s,%s,%s,%s)",
                (s.title, s.duration_sec, s.release_year, s.album_id),
            )
            song_id = cur.lastrowid
            for artist_id in s.artist_ids:
                cur.execute(
                    "INSERT INTO song_artists (song_id, artist_id) VALUES (%s,%s)",
                    (song_id, artist_id),
                )
        conn.commit()
    except pymysql.err.IntegrityError as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {"song_id": song_id}
