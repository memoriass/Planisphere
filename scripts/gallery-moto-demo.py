"""Save or restore the local, synthetic Moto S3 gallery preview objects."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / '.runtime' / 'priority-demo-moto-s3.zip'
BUCKET = 'planisphere-demo'
ENDPOINT = 'http://127.0.0.1:5005'


def client(endpoint):
    return boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                        aws_access_key_id='moto', aws_secret_access_key='moto',
                        config=Config(s3={'addressing_style': 'path'}))


def snapshot(s3, archive_path, bucket):
    entries = []
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path, 'w', ZIP_DEFLATED) as archive:
        for page in s3.get_paginator('list_objects_v2').paginate(Bucket=bucket):
            for item in page.get('Contents', []):
                key = item['Key']
                response = s3.get_object(Bucket=bucket, Key=key)
                try:
                    body = response['Body'].read()
                finally:
                    response['Body'].close()
                member = f'objects/{len(entries):04d}'
                archive.writestr(member, body)
                entries.append({'key': key, 'member': member, 'sha256': sha256(body).hexdigest(),
                                'contentType': response.get('ContentType', 'application/octet-stream')})
        archive.writestr('manifest.json', json.dumps({'bucket': bucket, 'objects': entries}, indent=2))
    print(f'Saved {len(entries)} Moto objects to {archive_path}')


def restore(s3, archive_path, bucket, endpoint):
    if not archive_path.is_file():
        raise SystemExit(f'Snapshot missing: {archive_path}')
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError as error:
        if error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') != 404:
            raise
        s3.create_bucket(Bucket=bucket)
    with ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        if manifest['bucket'] != bucket:
            raise SystemExit('Snapshot bucket does not match the local demo bucket.')
        for item in manifest['objects']:
            body = archive.read(item['member'])
            if sha256(body).hexdigest() != item['sha256']:
                raise SystemExit(f"Snapshot digest mismatch for {item['key']}")
            s3.put_object(Bucket=bucket, Key=item['key'], Body=body,
                          ContentType=item['contentType'])
    print(f"Restored {len(manifest['objects'])} Moto objects to {endpoint}/{bucket}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('snapshot', 'restore'))
    args = parser.parse_args()
    s3 = client(ENDPOINT)
    if args.action == 'snapshot':
        snapshot(s3, ARCHIVE, BUCKET)
    else:
        restore(s3, ARCHIVE, BUCKET, ENDPOINT)
