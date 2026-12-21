"""Private document storage adapter with an optional S3-compatible backend."""
import os
from pathlib import Path


# Anchor default storage to the repository, not the uvicorn working directory.
BACKEND_ROOT = Path(__file__).resolve().parents[4]


def private_document_root():
    return Path(os.getenv("LOS_PRIVATE_DOCUMENT_ROOT", str(BACKEND_ROOT / "private-documents"))).expanduser().resolve()


def private_read_roots():
    configured = os.getenv("LOS_PRIVATE_DOCUMENT_ROOT")
    # Explicit configuration is authoritative. Without it, support both historical
    # launch directories of this checkout; never search arbitrary filesystem roots.
    if configured:
        return (private_document_root(),)
    return (private_document_root(), (BACKEND_ROOT.parent / "private-documents").resolve())


def put_private_object(key: str, content: bytes, content_type: str) -> str:
    bucket = os.getenv("LOS_S3_BUCKET")
    if bucket:
        import boto3
        client = boto3.client(
            "s3",
            endpoint_url=os.getenv("LOS_S3_ENDPOINT_URL"),
            region_name=os.getenv("LOS_S3_REGION", "us-east-1"),
            aws_access_key_id=os.getenv("LOS_S3_ACCESS_KEY"),
            aws_secret_access_key=os.getenv("LOS_S3_SECRET_KEY"),
        )
        client.put_object(Bucket=bucket, Key=key, Body=content,
                          ContentType=content_type, ACL="private")
        return f"s3://{bucket}/{key}"
    root = private_document_root()
    target = (root / key).resolve()
    if root not in target.parents:
        raise ValueError("Invalid private object key")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return str(target)



def get_private_object(key: str) -> tuple[bytes, str]:
    if key.startswith("s3://"):
        import boto3
        from urllib.parse import urlparse
        parsed = urlparse(key)
        client = boto3.client("s3", endpoint_url=os.getenv("LOS_S3_ENDPOINT_URL"),
            region_name=os.getenv("LOS_S3_REGION", "us-east-1"),
            aws_access_key_id=os.getenv("LOS_S3_ACCESS_KEY"),
            aws_secret_access_key=os.getenv("LOS_S3_SECRET_KEY"))
        result = client.get_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))
        return result["Body"].read(), result.get("ContentType", "application/octet-stream")
    for root in private_read_roots():
        path = (root / key).resolve()
        if root in path.parents and path.is_file():
            return path.read_bytes(), "application/octet-stream"
    raise FileNotFoundError("Stored private document is unavailable")


def legacy_document_root():
    return Path(os.getenv("DOCUMENT_STORAGE_PATH", str(BACKEND_ROOT / "storage"))).expanduser().resolve()


def get_application_document(key: str) -> tuple[bytes, str]:
    """Read the same scoped legacy or private object used by case downloads."""
    if not key.startswith("s3://"):
        root = legacy_document_root()
        path = (root / key).resolve()
        if root in path.parents and path.is_file():
            return path.read_bytes(), "application/octet-stream"
    return get_private_object(key)
