"""Vector search in Qdrant: which photos look alike. It is an index, not the truth: every hit is checked in PostgreSQL."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid5

import httpx
import numpy as np

NAME = "looks"
SPACE = UUID("5f0c4c1e-51a8-4f0b-9f0a-2f5f6b1f2a10")


@dataclass(frozen=True)
class Hit:
    id: UUID
    photo: int
    look: float


class Vectors:
    def __init__(self, url: str, key: str = "", name: str = NAME):
        self.name = name
        self.http = httpx.AsyncClient(base_url=url, timeout=10, headers={"api-key": key} if key else {}, transport=httpx.AsyncHTTPTransport(retries=2))

    async def close(self):
        await self.http.aclose()

    async def ready(self, shards=2):
        if (await self.http.get(f"/collections/{self.name}/exists")).json()["result"]["exists"]:
            return
        made = await self.http.put(f"/collections/{self.name}", json={
            "vectors": {"size": 512, "distance": "Cosine", "on_disk": True},
            "quantization_config": {"scalar": {"type": "int8", "always_ram": True}},
            "hnsw_config": {"payload_m": 16, "m": 0},  # one small graph per organisation instead of a big one for all
            "shard_number": shards,
        })
        if made.status_code not in (200, 409):  # 409: another copy created it a moment earlier
            made.raise_for_status()
        for field, schema in (("org", {"type": "keyword", "is_tenant": True}), ("side", "keyword")):
            (await self.http.put(f"/collections/{self.name}/index", params={"wait": "true"}, json={"field_name": field, "field_schema": schema})).raise_for_status()

    async def put(self, org: str, side: str, id: UUID, vectors: dict[int, np.ndarray]):
        """side is 'found', 'lost' or 'told' (a description). Writing the same one twice changes nothing."""
        points = [
            {"id": str(uuid5(SPACE, f"{id}/{n}")), "vector": v.astype(float).round(6).tolist(), "payload": {"org": org, "side": side, "ref": str(id), "photo": n}}
            for n, v in vectors.items()
        ]
        (await self.http.put(f"/collections/{self.name}/points", params={"wait": "true"}, json={"points": points})).raise_for_status()

    async def get(self, id: UUID, photos: list[int]) -> dict[int, np.ndarray]:
        wanted = {str(uuid5(SPACE, f"{id}/{n}")): n for n in photos}
        answer = await self.http.post(f"/collections/{self.name}/points", json={"ids": list(wanted), "with_vector": True, "with_payload": False})
        answer.raise_for_status()
        return {wanted[p["id"]]: np.float32(p["vector"]) for p in answer.json()["result"]}

    async def near(self, org: str, side: str, vector: np.ndarray, most=12) -> list[Hit]:
        answer = await self.http.post(f"/collections/{self.name}/points/query", json={
            "query": vector.astype(float).round(6).tolist(), "limit": most, "with_payload": ["ref", "photo"],
            "filter": {"must": [{"key": "org", "match": {"value": org}}, {"key": "side", "match": {"value": side}}]},
            "params": {"quantization": {"rescore": True}},
        })
        answer.raise_for_status()
        return [Hit(UUID(p["payload"]["ref"]), p["payload"]["photo"], p["score"]) for p in answer.json()["result"]["points"]]

    async def remove(self, *ids: UUID):
        if ids:
            (await self.http.post(f"/collections/{self.name}/points/delete", params={"wait": "true"}, json={
                "filter": {"must": [{"key": "ref", "match": {"any": [str(i) for i in ids]}}]},
            })).raise_for_status()

    async def count(self) -> int:
        return (await self.http.post(f"/collections/{self.name}/points/count", json={"exact": False})).json()["result"]["count"]
