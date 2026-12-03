#!/usr/bin/env python3
"""Local static server with a private environment configuration endpoint."""
import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)

class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != '/api/seed-audio':
            self.send_error(404)
            return
        origin = self.headers.get('Origin', '')
        if origin not in (f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}'):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 50000:
                raise ValueError('请求大小不合法')
            args = json.loads(self.rfile.read(size))
            if not isinstance(args, dict) or not isinstance(args.get('brief'), str) or not 0 < len(args['brief']) <= 10000:
                raise ValueError('请填写不超过 10000 字的声音描述')
            key = args.get('apiKey', '').strip() or os.environ.get('ARK_API_KEY', '')
            if not key:
                env = ROOT / '.env'
                if env.is_file():
                    for line in env.read_text(encoding='utf-8').splitlines():
                        if line.startswith('ARK_API_KEY='):
                            key = line.partition('=')[2].strip().strip('"\'')
                            break
            if not key:
                raise ValueError('请在接口设置中填写火山方舟 API Key，或在本机 .env 配置 ARK_API_KEY')
            content = [{'type': 'text', 'text': args['brief']}]
            if args.get('speaker'):
                content.append({'type': 'audio_url', 'audio_url': {'url': 'speaker://' + args['speaker']}, 'role': 'reference_audio'})
            if args.get('referenceAudioUrl'):
                content.append({'type': 'audio_url', 'audio_url': {'url': args['referenceAudioUrl']}, 'role': 'reference_audio'})
            if args.get('referenceImageUrl'):
                content.append({'type': 'image_url', 'image_url': {'url': args['referenceImageUrl']}, 'role': 'reference_image'})
            model = args.get('model', 'doubao-seed-audio-1-5-261128').strip()
            payload = json.dumps({'model': model, 'content': content, 'output_format': 'mp3', 'include': ['subtitles.srt', 'subtitles.jsonl'], 'watermark': True}).encode()
            req = Request('https://ark.cn-beijing.volces.com/api/v3/contents/generations', data=payload, headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
            try:
                with urlopen(req, timeout=650) as response:
                    raw = response.read(2_000_000).decode('utf-8')
            except HTTPError as exc:
                try:
                    detail = json.loads(exc.read(100_000).decode('utf-8')).get('error', {})
                    message = detail.get('message', '') if isinstance(detail, dict) else ''
                except (ValueError, UnicodeError):
                    message = ''
                raise ValueError('火山方舟请求失败 HTTP ' + str(exc.code) + ('：' + message if message else '')) from None
            result = json.loads(raw)
            body = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(200)
        except (ValueError, URLError, HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            body = json.dumps({'error': str(exc) if isinstance(exc, ValueError) else '连接豆包服务失败'}, ensure_ascii=False).encode()
            self.send_response(400 if isinstance(exc, ValueError) else 502)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/local-config.js':
            key = os.environ.get('AETHER_API_KEY', '')
            env = ROOT / '.env'
            if not key and env.is_file():
                for line in env.read_text(encoding='utf-8').splitlines():
                    if line.startswith('AETHER_API_KEY='):
                        key = line.partition('=')[2].strip().strip('"\'')
                        break
            data = ('window.AETHER_API_KEY = ' + json.dumps(key) + ';\n').encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if any(part.startswith('.') for part in path.split('/') if part):
            self.send_error  (404)
            return
        super().do_GET()

    def do_HEAD(self):
        if self.path.split('?', 1)[0] == '/local-config.js' or any(part.startswith('.') for part in unquote(urlsplit(self.path).path).split('/') if part):
            self.send_error(404)
            return
        super().do_HEAD()

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1]) if len(sys.argv) > 1 else 8765), Handler).serve_forever()
