import os
import tempfile
from functools import lru_cache
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024


def backend():
    mode = os.environ["DOCUMENT_BACKEND"]
    if mode not in ("local", "aws"):
        raise ValueError("Choose local or aws")
    return mode


@lru_cache
def aws(service):
    import boto3
    from botocore.config import Config

    return boto3.client(
        service,
        config=Config(
            connect_timeout=4, read_timeout=15, retries={"total_max_attempts": 3}
        ),
    )


def key(job_id):
    return f"uploads/{job_id}.pdf"


def path(job_id):
    return Path(os.environ["DOCUMENT_DIR"]) / key(job_id)


def put(job_id, data):
    if backend() == "aws":
        aws("s3").put_object(
            Bucket=os.environ["DOCUMENT_BUCKET"],
            Key=key(job_id),
            Body=data,
            ContentType="application/pdf",
            ServerSideEncryption="AES256",
        )
        return
    target = path(job_id)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, target)


def read(job_id):
    if backend() == "local":
        return path(job_id).read_bytes()
    return (
        aws("s3")
        .get_object(Bucket=os.environ["DOCUMENT_BUCKET"], Key=key(job_id))["Body"]
        .read(MAX_BYTES + 1)
    )
