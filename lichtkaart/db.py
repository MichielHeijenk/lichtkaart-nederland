"""Database helpers."""
from __future__ import annotations

import numpy as np

from .config import Grid, conninfo, sqlalchemy_url


def get_engine():
    from sqlalchemy import create_engine

    return create_engine(sqlalchemy_url())


def execute(statement: str) -> None:
    import psycopg

    with psycopg.connect(conninfo()) as conn:
        conn.execute(statement)


def write_grid_values(table: str, arr: np.ndarray, grid: Grid) -> int:
    """Write a raster that is aligned to the grid as a table (i, j, val).

    Only finite values are written. Uses COPY, which is much faster than INSERTs.
    Returns the number of rows written.
    """
    import psycopg
    from psycopg import sql

    if arr.shape != (grid.ny, grid.nx):
        raise ValueError(f"Array heeft vorm {arr.shape}, grid verwacht {(grid.ny, grid.nx)}")

    rows, cols = np.nonzero(np.isfinite(arr))
    i, j = grid.ij_from_rowcol(rows, cols)
    vals = arr[rows, cols].astype(float)

    ident = sql.Identifier(table)
    with psycopg.connect(conninfo()) as conn, conn.cursor() as cur:
        cur.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(ident))
        cur.execute(
            sql.SQL(
                "CREATE TABLE {} (i int NOT NULL, j int NOT NULL, val double precision, "
                "PRIMARY KEY (i, j))"
            ).format(ident)
        )
        with cur.copy(sql.SQL("COPY {} (i, j, val) FROM STDIN").format(ident)) as copy:
            for row in zip(i.tolist(), j.tolist(), vals.tolist()):
                copy.write_row(row)
    return len(vals)
