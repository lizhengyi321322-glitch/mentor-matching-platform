"""Build a source-only archive, excluding local accounts, sessions and dependencies."""
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parent.parent
# Windows cmd.exe can misparse UTF-8 text in files using LF-only line endings.
for path in ROOT.iterdir():
    if path.is_file() and path.suffix.lower() in ('.cmd','.bat'):
        path.write_bytes(path.read_text(encoding='utf-8-sig').replace('\r\n','\n').replace('\n','\r\n').encode('utf-8'))
for path in (ROOT/'reference').glob('*.html'):
    content=path.read_text(encoding='utf-8')
    content=re.sub(r'(name="csrfmiddlewaretoken" value=")[^"]*',r'\1REFERENCE_TOKEN_REMOVED',content)
    path.write_text(content,encoding='utf-8')

files=['app.py','demo_access.py','serve.py','seed.json','requirements.txt','start.bat','setup-windows.cmd','README.md','.gitignore','.gitattributes','package.json','package-lock.json','Dockerfile','.dockerignore','compose.yaml','.env.example']
for folder in ['templates','static','scripts','tests','docs','reference','deploy','logs']:
    files.extend(str(path.relative_to(ROOT)) for path in (ROOT/folder).rglob('*')
        if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc')
output=ROOT/'研路-可运行源码.zip'
with ZipFile(output,'w',ZIP_DEFLATED) as archive:
    for name in sorted(files):
        archive.write(ROOT/name,arcname='yanlu/'+name.replace('\\','/'))
print(f'{output.name}: {len(files)} files, {output.stat().st_size:,} bytes')
