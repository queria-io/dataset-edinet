"""Conditional ZIP uploads and authenticated reads using the publication store."""

from contextlib import closing
import re
import time
from urllib.parse import urlsplit

import boto3
from botocore.exceptions import ClientError


class ZipStore:
    def __init__(self, connect):
        self.connect = connect
        self.refresh_at = 0
        self.connection()

    def connection(self):
        # The temporary publication credentials last one hour. Ingestion can take longer.
        if time.monotonic() >= self.refresh_at:
            self.current = self.connect()
            self.refresh_at = time.monotonic() + 45 * 60
        return self.current

    def put_file(self, key, path, *, content_type, if_none_match):
        client, bucket, prefix = self.connection()
        with path.open("rb") as body:
            try:
                client.put_object(Bucket=bucket, Key=prefix + key, Body=body,
                                  ContentType=content_type, IfNoneMatch=if_none_match)
            except ClientError as error:
                # On a retry the object may exist. The caller always checks the stored bytes.
                if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
                    raise

    def get(self, key):
        client, bucket, prefix = self.connection()
        with closing(client.get_object(Bucket=bucket, Key=prefix + key)["Body"]) as body:
            return body.read()


def open_store(remote):
    if remote.startswith("s3://"):
        url = urlsplit(remote)
        prefix = url.path.strip("/")
        return ZipStore(lambda: (boto3.client("s3"), url.netloc, prefix + "/" if prefix else ""))

    match = re.fullmatch(r"https://data\.queria\.io/datasets/([a-z0-9_-]+/[a-z0-9_-]+)/?", remote)
    if not match:
        raise ValueError("Expected a Queria dataset URL")
    # The build already uses this scoped exchange. Never read back from the public cache.
    import publish_v2

    return ZipStore(lambda: publish_v2.client(publish_v2.credentials(match[1])))
