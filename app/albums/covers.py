"""Propagate cached covers on writes, never walk subtrees while listing albums."""
import sqlalchemy as sa

from database.models import Album


def refresh_one(session, album_id):
    refresh_many(session, [album_id])


def refresh_many(session, album_ids):
    if not album_ids:
        return
    # Same-depth nodes are independent; descendants are processed before parents in one transaction.
    session.execute(sa.text("""
        WITH targets AS MATERIALIZED (SELECT unnest(CAST(:ids AS integer[])) AS id),
        direct AS (
          SELECT m.album_id, max(m.post_id) AS media_id
          FROM gallery_media m JOIN targets t ON t.id = m.album_id
          WHERE m.status = 'ready' GROUP BY m.album_id
        ), nested AS (
          SELECT a.parent_id, max(c.owner_media_id) AS owner_id,
                 max(c.public_media_id) FILTER (WHERE a.visibility = 'public') AS public_id
          FROM gallery_album a JOIN targets t ON t.id = a.parent_id
          JOIN gallery_album_cover c ON c.album_id = a.id GROUP BY a.parent_id
        )
        INSERT INTO gallery_album_cover (album_id, owner_media_id, public_media_id)
        SELECT t.id,
               nullif(greatest(coalesce(d.media_id, 0), coalesce(n.owner_id, 0)), 0),
               nullif(greatest(coalesce(d.media_id, 0), coalesce(n.public_id, 0)), 0)
        FROM targets t LEFT JOIN direct d ON d.album_id = t.id
        LEFT JOIN nested n ON n.parent_id = t.id
        ON CONFLICT (album_id) DO UPDATE SET
          owner_media_id = excluded.owner_media_id,
          public_media_id = excluded.public_media_id
    """), {"ids": album_ids})


def refresh_ancestors(session, album_id):
    # Caller holds the same owner lock as structural changes and thumbnail commits.
    from app.albums.albums import path_to
    for album in reversed(path_to(session, album_id)):
        refresh_one(session, album["id"])


def rebuild(session):
    """One-time backfill for an existing PoC; process children before parents."""
    from app.albums.albums import lock_owner
    for owner in session.scalars(sa.select(Album.owner_id).distinct().order_by(Album.owner_id)):
        lock_owner(session, owner)
    ids = session.scalars(sa.text("""
        WITH RECURSIVE tree AS (
          SELECT id, 0 AS depth FROM gallery_album WHERE parent_id IS NULL
          UNION ALL
          SELECT a.id, tree.depth + 1 FROM gallery_album a JOIN tree ON a.parent_id = tree.id
        ) SELECT id FROM tree ORDER BY depth DESC, id
    """)).all()
    for album_id in ids:
        refresh_one(session, album_id)
