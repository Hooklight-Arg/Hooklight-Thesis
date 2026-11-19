"""Serve the public UI with the same security policy as the API.

Image entrypoint: python /app/serve_public_web.py --directory /web --port 8765
"""
import argparse
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import re
from app.security_headers import headers


VIDEO_RANGE = re.compile(r"bytes=([0-9]{0,19})-([0-9]{0,19})", re.IGNORECASE)


class SecurePublicHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        # Browsers request individual ranges when seeking in an MP4.
        self.video_bytes_left = None
        byte_range = VIDEO_RANGE.fullmatch(self.headers.get('Range', ''))
        if (self.command != 'GET' or not byte_range or self.headers.get('If-Range')
                or self.headers.get('If-Modified-Since')):
            return super().send_head()
        first, last = byte_range.groups()
        path = Path(self.translate_path(self.path))
        if path.suffix.lower() != '.mp4' or not (first or last):
            return super().send_head()
        try:
            video = path.open('rb')
        except OSError:
            return super().send_head()

        info = os.fstat(video.fileno())
        size = info.st_size
        start = int(first) if first else max(size - int(last), 0)
        end = min(int(last), size - 1) if first and last else size - 1
        if start > end:
            video.close()
            self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            self.send_header('Content-Range', f'bytes */{size}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None

        video.seek(start)
        self.video_bytes_left = end - start + 1
        self.send_response(HTTPStatus.PARTIAL_CONTENT)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(self.video_bytes_left))
        self.send_header('Last-Modified', self.date_time_string(info.st_mtime))
        self.end_headers()
        return video

    def copyfile(self, source, outputfile):
        if self.video_bytes_left is None:
            return super().copyfile(source, outputfile)
        while self.video_bytes_left > 0:
            chunk = source.read(min(self.video_bytes_left, 64 * 1024))
            if not chunk:
                break
            outputfile.write(chunk)
            self.video_bytes_left -= len(chunk)

    def end_headers(self):
        public_https=os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL','').startswith('https://')
        for key,value in headers(Path(self.directory),https=public_https).items():
            self.send_header(key,value)
        super().end_headers()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',default='/web')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--bind',default='0.0.0.0')
    args=parser.parse_args()
    ThreadingHTTPServer((args.bind,args.port),partial(SecurePublicHandler,directory=args.directory)).serve_forever()
