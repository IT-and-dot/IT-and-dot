import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from botocore.response import StreamingBody

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredObject:
    body: StreamingBody
    size: int


class S3Storage:
    def __init__(self) -> None:
        endpoint = os.getenv("S3_ENDPOINT_URL") or None
        self.bucket = os.getenv("S3_BUCKET", "documents")
        try:
            self.client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                region_name=os.getenv("S3_REGION", "us-east-1"),
                aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
                aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
                config=Config(
                    connect_timeout=3,
                    read_timeout=15,
                    retries={"mode": "standard", "total_max_attempts": 2},
                    s3={"addressing_style": "path"} if endpoint else None,
                ),
            )
        except BotoCoreError as error:
            raise StorageError("S3 configuration is unavailable") from error

    def put(self, key: str, stream: BinaryIO, size: int, content_type: str) -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=stream,
                ContentLength=size,
                ContentType=content_type,
            )
        except (BotoCoreError, ClientError) as error:
            raise StorageError("S3 upload failed") from error

    def get(self, key: str) -> StoredObject:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as error:
            raise StorageError("S3 download failed") from error
        return StoredObject(response["Body"], response["ContentLength"])

    def discard_failed_upload(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError):
            logger.exception("Could not remove object from failed upload: %s", key)


@lru_cache(maxsize=1)
def storage() -> S3Storage:
    return S3Storage()
