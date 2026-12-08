import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pymysql
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "init.sql"


def get_conn():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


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
    for _ in range(10):
        try:
            init_schema()
            break
        except pymysql.err.OperationalError:
            time.sleep(3)
    else:
        raise RuntimeError("Database is not available")
    yield


app = FastAPI(title="Spotify-like API", lifespan=lifespan)

def db():
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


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


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/artists")
def list_artists(conn=Depends(db)):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM artists ORDER BY artist_id")
        return cur.fetchall()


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
def list_albums(conn=Depends(db)):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM albums ORDER BY album_id")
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
def list_songs(conn=Depends(db)):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.song_id, s.title, s.duration_sec, s.release_year, s.album_id,
                   GROUP_CONCAT(a.name SEPARATOR ', ') AS artists
            FROM songs s
            LEFT JOIN song_artists sa ON sa.song_id = s.song_id
            LEFT JOIN artists a ON a.artist_id = sa.artist_id
            GROUP BY s.song_id
            ORDER BY s.song_id
            """
        )
        return cur.fetchall()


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
