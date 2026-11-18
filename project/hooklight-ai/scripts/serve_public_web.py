"""Serve the public UI with the same security policy as the API.

Image entrypoint: python /app/serve_public_web.py --directory /web --port 8765
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
from app.security_headers import headers


class SecurePublicHandler(SimpleHTTPRequestHandler):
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
