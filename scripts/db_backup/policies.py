"""Policies for a new, dedicated S3 bucket. Materialize only outside the checkout."""

from __future__ import annotations

import ipaddress
import re

VERSION = "2012-10-17"
LIFECYCLE = {
    "Rules": [
        {
            "ID": "expire-production-pg16",
            "Filter": {"Prefix": "production/pg16/"},
            "Status": "Enabled",
            "Expiration": {"Days": 90},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
        }
    ]
}
PUBLIC_BLOCK = {
    "BlockPublicAcls": True,
    "IgnorePublicAcls": True,
    "BlockPublicPolicy": True,
    "RestrictPublicBuckets": True,
}
ENCRYPTION = {"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}


def policies(bucket: str, account: str, ip: str) -> tuple[dict, dict]:
    if not re.fullmatch(r"carbohydratepro-db-backup-[a-z0-9-]+", bucket):
        raise ValueError("Invalid backup bucket")
    if not re.fullmatch("[0-9]{12}", account):
        raise ValueError("Invalid owner")
    address = ipaddress.IPv4Address(ip)
    arn = f"arn:aws:s3:::{bucket}"
    prefix = f"{arn}/production/pg16/"
    writer = {
        "Version": VERSION,
        "Statement": [
            {
                "Sid": "CreateOnly",
                "Effect": "Allow",
                "Action": "s3:PutObject",
                "Resource": prefix + "*.aesgcm",
                "Condition": {
                    "StringEquals": {
                        "s3:x-amz-server-side-encryption": "AES256",
                        "s3:ResourceAccount": account,
                    },
                    "Bool": {"aws:SecureTransport": "true"},
                    "Null": {"s3:if-none-match": "false"},
                    "IpAddress": {"aws:SourceIp": f"{address}/32"},
                },
            }
        ],
    }
    deny_write = {
        "Effect": "Deny",
        "Principal": "*",
        "Action": "s3:PutObject",
        "Resource": f"{arn}/*",
    }
    guard = {
        "Version": VERSION,
        "Statement": [
            {
                "Sid": "RequireTLS",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:*",
                "Resource": [arn, f"{arn}/*"],
                "Condition": {"Bool": {"aws:SecureTransport": "false"}},
            },
            {
                **deny_write,
                "Sid": "RequireSSES3",
                "Condition": {"StringNotEquals": {"s3:x-amz-server-side-encryption": "AES256"}},
            },
            {
                **deny_write,
                "Sid": "RequireCreateOnly",
                "Condition": {"Null": {"s3:if-none-match": "true"}},
            },
        ],
    }
    return writer, guard
