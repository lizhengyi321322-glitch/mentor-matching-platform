"""Turn the saved public pages into local seed data and reusable auth templates."""
import json
import re
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / 'reference'
OUT = ROOT / 'templates'
OUT.mkdir(exist_ok=True)

def text(el):
    return el.get_text(' ', strip=True) if el else ''

home = BeautifulSoup((REF / 'home.html').read_text(encoding='utf-8'), 'html.parser')
mentors = []
for card in home.select('.prof-card'):
    mid = int(card.select_one('a[href]').get('href').split('/')[-2])
    soup = BeautifulSoup((REF / f'mentors_{mid}.html').read_text(encoding='utf-8'), 'html.parser')
    hero = soup.select_one('.profile-hero')
    h1 = hero.select_one('h1')
    title = text(h1.select_one('.prof-title'))
    name = text(h1).replace(title, '').strip()
    quota = [int(x) for x in re.findall(r'\d+', text(hero.select_one('.pq-num')))]
    sections = {}
    for section in soup.select('section.pcard'):
        heading = text(section.select_one('h2'))
        if heading:
            sections[heading] = section
    req = {text(x.select_one('.req-label')): text(x.select_one('.req-value')) for x in soup.select('.req-item')}
    topics = [{'title': text(x.select_one('.topic-title')), 'description': text(x.select_one('.topic-desc'))} for x in soup.select('.topic-item')]
    pubs = [{'year': text(x.select_one('.pub-year')), 'title': text(x.select_one('.pub-title')), 'venue': text(x.select_one('.pub-venue')), 'note': text(x.select_one('.pub-note'))} for x in soup.select('.pub-item')]
    mentors.append(dict(id=mid, name=name, title=title, department=text(hero.select_one('.profile-eyebrow')).split('·')[-1].strip(),
        lab=text(hero.select_one('.profile-meta')).split('·')[0].strip().replace('—',''), tags=[text(x) for x in hero.select('.tag')],
        color=card.select_one('.avatar').get('style', '').replace('background:', ''), claim=text(card.select_one('.claim-chip')),
        bio=text(soup.select_one('.pcard-body')), quota=quota[-1], remaining=quota[0], topics=topics, publications=pubs,
        requirements=req, alumni=text(soup.select_one('.alumni-text')), size=text(soup.select_one('.gs-num')) or '0', archived=mid in (8,9)))
(ROOT / 'seed.json').write_text(json.dumps(mentors, ensure_ascii=False, indent=2), encoding='utf-8')
for name in ('login', 'register', 'forgot'):
    soup = BeautifulSoup((REF / f'accounts_{name}.html').read_text(encoding='utf-8'), 'html.parser')
    main = soup.select_one('main')
    for field in main.select('[name="csrfmiddlewaretoken"]'):
        field['value'] = '{{ csrf_token() }}'
    if name == 'login':
        note = main.select_one('.da-note')
        note.string = '本地演示账号，免密切换角色；全部操作仅保存到本机数据库。'
    content = main.decode_contents()
    if name == 'login':
        demo_accounts = main.select_one('.demo-accounts')
        content = content.replace(str(demo_accounts), '{% if demo %}' + str(demo_accounts) + '{% endif %}')
        content = content.replace('class="auth-wrap with-demo"', 'class="auth-wrap {{ \'with-demo\' if demo }}"')
    (OUT / f'{name}.html').write_text('{% extends "base.html" %}{% block content %}' + content + '{% endblock %}', encoding='utf-8')
print(f'Extracted {len(mentors)} mentors and 3 auth templates.')
