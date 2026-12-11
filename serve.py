"""Production entrypoint. Refuse to run an accidentally public, ungated demo."""
import os

os.environ.setdefault('YANLU_RESTRICTED_DEMO', '1')
os.environ.setdefault('YANLU_DEMO', '1')
if os.environ['YANLU_RESTRICTED_DEMO'] != '1':
    raise RuntimeError('此部署入口必须开启访问口令保护。')
if os.environ.get('YANLU_HTTPS') != '1' and os.environ.get('YANLU_ALLOW_LOCAL_HTTP') != '1':
    raise RuntimeError('在线演示必须启用 HTTPS；本机检查可设置 YANLU_ALLOW_LOCAL_HTTP=1。')

from waitress import serve
from app import app

if __name__ == '__main__':
    behind_proxy = os.environ.get('YANLU_TRUST_PROXY') == '1'
    options = dict(host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', '3001')),
        threads=4, max_request_body_size=5 * 1024 * 1024, expose_tracebacks=False)
    if behind_proxy:
        # Only use this behind a single private reverse proxy. Never expose its app port.
        options.update(trusted_proxy='*', trusted_proxy_count=1,
            trusted_proxy_headers={'x-forwarded-for','x-forwarded-proto','x-forwarded-host'},
            clear_untrusted_proxy_headers=True)
    serve(app, **options)
