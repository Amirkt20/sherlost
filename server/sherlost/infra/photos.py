"""Photo storage. Any S3-compatible service works; the app never keeps a file on its own disk."""
from __future__ import annotations

from aiobotocore.config import AioConfig
from aiobotocore.session import get_session
from botocore.exceptions import ClientError


class Photos:
    def __init__(self, endpoint: str, bucket: str):
        self.endpoint, self.bucket = endpoint or None, bucket

    async def open(self):
        config = AioConfig(
            max_pool_connections=32, connect_timeout=5, read_timeout=20, retries={"max_attempts": 4, "mode": "standard"},
            s3={"addressing_style": "path" if self.endpoint else "auto"},
            request_checksum_calculation="when_required", response_checksum_validation="when_required",
        )
        self._making = get_session().create_client("s3", endpoint_url=self.endpoint, config=config)
        self.s3 = await self._making.__aenter__()

    async def close(self):
        await self._making.__aexit__(None, None, None)

    async def ready(self):
        try:
            await self.s3.head_bucket(Bucket=self.bucket)
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
            try:
                await self.s3.create_bucket(Bucket=self.bucket)
            except ClientError as race:  # another copy created it a moment earlier
                if race.response["Error"]["Code"] not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                    raise

    async def put(self, key: str, data: bytes, kind: str):
        await self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=kind)

    async def get(self, key: str) -> bytes | None:
        try:
            answer = await self.s3.get_object(Bucket=self.bucket, Key=key)
            async with answer["Body"] as body:
                return await body.read()
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return None
            raise

    async def delete(self, *keys: str):
        for key in keys:
            await self.s3.delete_object(Bucket=self.bucket, Key=key)
