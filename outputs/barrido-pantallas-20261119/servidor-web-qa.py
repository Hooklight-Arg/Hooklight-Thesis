"""Real public assets plus a GET-only proxy to the isolated API, on its own port."""
import sys
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'project/hooklight-ai/api'),str(ROOT/'project/hooklight-ai/scripts')]
from serve_public_web import SecurePublicHandler

class ReadOnlyPreview(SecurePublicHandler):
    def do_GET(self):
        if not self.path.startswith('/v1/'):
            return super().do_GET()
        try:
            forwarded={'Accept':'application/json'}
            if self.headers.get('X-Hooklight-Verify-Visitor'):
                forwarded['X-Hooklight-Verify-Visitor']=self.headers['X-Hooklight-Verify-Visitor']
            response=urlopen(Request('http://127.0.0.1:8026'+self.path,headers=forwarded),timeout=60)
        except HTTPError as error:
            response=error
        with response:
            body=response.read()
            self.send_response(response.status)
            self.send_header('Content-Type',response.headers.get('Content-Type','application/json'))
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            self.wfile.write(body)

if __name__=='__main__':
    ThreadingHTTPServer(('127.0.0.1',8776),partial(ReadOnlyPreview,directory=str(ROOT/'project/web'))).serve_forever()
