"""Bounded post-capture S3 reads, yielded in the original listing order."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor


def download_page(client, bucket, contents, *, workers=8):
    """Read at most eight objects ahead; preserve each actual SDK response."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError('PLATFORM_DOWNLOAD_WORKER_LIMIT')
    remaining = iter(contents)
    pending = deque()

    def read(item):
        request = {'Bucket': bucket, 'Key': item['Key']}
        if item.get('ETag'):
            request['IfMatch'] = item['ETag']
        if item.get('VersionId'):
            request['VersionId'] = item['VersionId']
        response = client.get_object(**request)
        body = response['Body']
        try:
            if item.get('ETag') and response.get('ETag') != item['ETag']:
                raise ValueError('PLATFORM_LISTED_OBJECT_ETAG_CHANGED')
            if item.get('VersionId') and response.get('VersionId') != item['VersionId']:
                raise ValueError('PLATFORM_LISTED_OBJECT_VERSION_CHANGED')
            data = body.read()
        finally:
            body.close()
        return response, data

    executor = ThreadPoolExecutor(max_workers=workers)
    try:
        def enqueue():
            try:
                item = next(remaining)
            except StopIteration:
                return False
            pending.append((item, executor.submit(read, item)))
            return True

        for _ in range(workers):
            if not enqueue():
                break
        while pending:
            item, future = pending.popleft()
            response, data = future.result()
            yield item, response, data
            enqueue()
    finally:
        for _, future in pending:
            future.cancel()
        # Active SDK reads own their response bodies; join them so every body is
        # closed before releasing the collection lock. S3 socket timeouts apply.
        executor.shutdown(wait=True, cancel_futures=True)
