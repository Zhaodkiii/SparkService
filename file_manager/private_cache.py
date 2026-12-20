"""Keep cached health responses from outliving embedded private attachment links."""
import re
import time


class PrivateAttachmentCacheMiddleware:
    window = 300  # OSS links live for 600 seconds.
    tag = re.compile(r'^"spark-([0-9]+)-([a-f0-9]{32})"$')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != 'GET' or not request.path_info.startswith('/api/v1/medical/'):
            return self.get_response(request)
        period = str(int(time.time()) // self.window)
        match = self.tag.fullmatch(request.META.get('HTTP_IF_NONE_MATCH', ''))
        current = match and match[1] == period
        if current:
            request.META['HTTP_IF_NONE_MATCH'] = f'"{match[2]}"'
            # Request headers may have been cached by an outer middleware.
            request.__dict__.pop('headers', None)
        response = self.get_response(request)
        if current and response.status_code == 304:
            response['ETag'] = match[0]
        elif (response.status_code == 200 and not response.streaming
              and b'OSSAccessKeyId=' in response.content and b'Signature=' in response.content):
            tag = response.get('ETag', '').strip('"')
            if re.fullmatch('[a-f0-9]{32}', tag):
                response['ETag'] = f'"spark-{period}-{tag}"'
        else:
            return response
        # Revalidation within the same five-minute window can return 304.
        response['Cache-Control'] = 'private, max-age=0, must-revalidate'
        return response
