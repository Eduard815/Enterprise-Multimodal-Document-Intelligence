"""In-process index (numpy cosine + exact BM25) persisted to disk.

Implements the same contract as the Qdrant adapter so tests/benchmarks/offline demo run
without services. Several processes (API + worker) share it through the files on disk:
readers reload a collection when its file changed.
"""

from __future__ import annotations

import json
import math
import os
import pickle
import threading
from pathlib import Path

import numpy as np

from packages.indexing.base import (
    BM25_B,
    BM25_K1,
    IndexPoint,
    ScoredPoint,
    SearchFilter,
    encode_sparse_query,
)


class _Collection:
    def __init__(self, dim: int):
        self.dim = dim
        self.points: dict[str, IndexPoint] = {}
        self._matrix: np.ndarray | None = None
        self._ids: list[str] = []
        self._df: dict[str, int] | None = None
        self._avgdl = 1.0

    def invalidate(self) -> None:
        self._matrix = None
        self._df = None

    def matrix(self) -> tuple[np.ndarray, list[str]]:
        if self._matrix is None:
            self._ids = list(self.points)
            self._matrix = (
                np.array([self.points[i].dense for i in self._ids], dtype=np.float32)
                if self._ids
                else np.zeros((0, self.dim), dtype=np.float32)
            )
        return self._matrix, self._ids

    def df(self) -> dict[str, int]:
        if self._df is None:
            df: dict[str, int] = {}
            total = 0
            for p in self.points.values():
                total += sum(p.terms.values())
                for t in p.terms:
                    df[t] = df.get(t, 0) + 1
            self._df = df
            self._avgdl = total / max(1, len(self.points))
        return self._df


class LocalIndex:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else None
        if self.root:
            self.root.mkdir(parents=True, exist_ok=True)
        self._cols: dict[str, _Collection] = {}
        self._mtimes: dict[str, float] = {}
        self._aliases: dict[str, str] = {}
        self._lock = threading.RLock()
        self._load_aliases()

    # ------------------------------------------------------------------ persistence
    def _file(self, name: str) -> Path | None:
        return self.root / f"{name}.pkl" if self.root else None

    def _alias_file(self) -> Path | None:
        return self.root / "aliases.json" if self.root else None

    def _load_aliases(self) -> None:
        f = self._alias_file()
        if f and f.exists():
            self._aliases = json.loads(f.read_text())

    def _save(self, name: str) -> None:
        f = self._file(name)
        if not f:
            return
        tmp = f.with_suffix(".tmp")
        with tmp.open("wb") as fh:
            pickle.dump({"dim": self._cols[name].dim, "points": self._cols[name].points}, fh)
        os.replace(tmp, f)
        self._mtimes[name] = f.stat().st_mtime

    def _col(self, name: str) -> _Collection | None:
        name = self._aliases.get(name, name) if self.root is None else self._resolve(name)
        f = self._file(name)
        if f and f.exists() and self._mtimes.get(name) != f.stat().st_mtime:
            with f.open("rb") as fh:
                data = pickle.load(fh)
            col = _Collection(data["dim"])
            col.points = data["points"]
            self._cols[name] = col
            self._mtimes[name] = f.stat().st_mtime
        return self._cols.get(name)

    def _resolve(self, name: str) -> str:
        self._load_aliases()
        return self._aliases.get(name, name)

    # ------------------------------------------------------------------ admin
    def ensure_collection(self, name: str, dim: int) -> None:
        with self._lock:
            if self._col(name) is None:
                self._cols[name] = _Collection(dim)
                self._save(name)

    def drop_collection(self, name: str) -> None:
        with self._lock:
            self._cols.pop(name, None)
            f = self._file(name)
            if f and f.exists():
                f.unlink()

    def collections(self) -> list[str]:
        names = set(self._cols)
        if self.root:
            names |= {p.stem for p in self.root.glob("*.pkl")}
        return sorted(names)

    def set_alias(self, alias: str, name: str) -> None:
        with self._lock:
            self._load_aliases()
            self._aliases[alias] = name
            f = self._alias_file()
            if f:
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._aliases))
                os.replace(tmp, f)  # atomic switch

    def get_alias(self, alias: str) -> str | None:
        self._load_aliases()
        return self._aliases.get(alias)

    def ping(self) -> bool:
        return True

    # ------------------------------------------------------------------ writes
    def upsert(self, name: str, points: list[IndexPoint]) -> None:
        with self._lock:
            col = self._col(name)
            if col is None:
                raise KeyError(f"collection {name} does not exist")
            for p in points:
                col.points[p.id] = p  # deterministic ids -> idempotent
            col.invalidate()
            self._save(self._resolve(name) if self.root else name)

    def delete_version(self, name: str, version_id: str, keep: list[str] | None = None) -> None:
        kept = set(keep or ())
        with self._lock:
            col = self._col(name)
            if col is None:
                return
            for pid in [
                i
                for i, p in col.points.items()
                if p.payload.get("version_id") == version_id and i not in kept
            ]:
                del col.points[pid]
            col.invalidate()
            self._save(self._resolve(name) if self.root else name)

    def set_version_payload(self, name: str, version_id: str, payload: dict) -> None:
        with self._lock:
            col = self._col(name)
            if col is None:
                return
            for p in col.points.values():
                if p.payload.get("version_id") == version_id:
                    p.payload.update(payload)
            self._save(self._resolve(name) if self.root else name)

    def count(self, name: str, version_id: str | None = None) -> int:
        col = self._col(name)
        if col is None:
            return 0
        if version_id is None:
            return len(col.points)
        return sum(1 for p in col.points.values() if p.payload.get("version_id") == version_id)

    # ------------------------------------------------------------------ search
    def search_dense(self, name: str, vector: list[float], flt: SearchFilter, k: int) -> list[ScoredPoint]:
        col = self._col(name)
        if col is None or not col.points:
            return []
        mat, ids = col.matrix()
        allowed = np.array([flt.matches(col.points[i].payload) for i in ids], dtype=bool)
        if not allowed.any():
            return []
        q = np.asarray(vector, dtype=np.float32)
        q = q / (np.linalg.norm(q) or 1.0)
        norms = np.linalg.norm(mat, axis=1)
        norms[norms == 0] = 1.0
        scores = (mat @ q) / norms
        scores[~allowed] = -np.inf
        top = np.argsort(-scores)[:k]
        return [
            ScoredPoint(
                chunk_id=col.points[ids[i]].chunk_id,
                score=float(scores[i]),
                payload=col.points[ids[i]].payload,
            )
            for i in top
            if np.isfinite(scores[i])
        ]

    def search_sparse(self, name: str, query: str, flt: SearchFilter, k: int) -> list[ScoredPoint]:
        col = self._col(name)
        if col is None or not col.points:
            return []
        _, terms = encode_sparse_query(query)
        df = col.df()
        n = len(col.points)
        out: list[ScoredPoint] = []
        for p in col.points.values():
            if not flt.matches(p.payload):
                continue
            dl = sum(p.terms.values()) or 1
            score = 0.0
            for t in terms:
                f = p.terms.get(t, 0)
                if not f:
                    continue
                idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
                score += idf * f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * dl / col._avgdl))
            if score > 0:
                out.append(ScoredPoint(chunk_id=p.chunk_id, score=score, payload=p.payload))
        out.sort(key=lambda s: -s.score)
        return out[:k]
