"""Collect public ZAIO pages and split the cleaned text into source-labelled chunks."""
import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import httpx
from read_pdf import Chunk, split_text

ROOT_URL = 'https://www.zaio.io/'
HEADERS = {'User-Agent': 'ZaioStudentRAG/2.0 (educational project)'}


def normalise_url(url, base=ROOT_URL):
    url = urldefrag(urljoin(base, url))[0]
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname not in {'zaio.io', 'www.zaio.io'}
            or parts.username or parts.password or parts.port not in (None, 443)):
        return None
    path = parts.path.rstrip('/') or '/'
    if any(path.lower().endswith(ext) for ext in
           ('.pdf', '.png', '.jpg', '.jpeg', '.svg', '.zip', '.mp4', '.webp')):
        return None
    return urlunsplit(('https', 'www.zaio.io', path, '', ''))


def clean_page(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else url
    links = list(dict.fromkeys(filter(None, (
        normalise_url(a.get('href', ''), url) for a in soup.select('a[href]')))))
    for node in soup.select('script, style, nav, header, footer, noscript, svg, '
                            '[role="navigation"], [role="banner"], [role="contentinfo"]'):
        node.decompose()
    body = soup.select_one('main, [role="main"], article') or soup.body or soup
    lines = []
    for line in body.get_text('\n', strip=True).splitlines():
        line = ' '.join(line.split())
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    return {'url': url, 'title': title, 'text': '\n'.join(lines)}, links


def fetch_html(client, url):
    # Check each redirect before requesting it, so off-site redirects are not crawled.
    for _ in range(5):
        response = client.get(url)
        if response.is_redirect:
            url = normalise_url(response.headers.get('location', ''), url)
            if url is None:
                raise ValueError('Redirect leaves the ZAIO website.')
            continue
        response.raise_for_status()
        if 'text/html' not in response.headers.get('content-type', ''):
            raise ValueError('URL did not return an HTML page.')
        return response.text, url
    raise ValueError('Too many redirects.')


def crawl(output=Path('data/website/pages.json'), max_pages=8, render=False, delay=0.5):
    if not 1 <= max_pages <= 50:
        raise ValueError('Choose between 1 and 50 pages.')
    queue, seen, pages, errors, hashes = deque([ROOT_URL]), set(), [], [], set()
    browser = manager = None
    try:
        if render:
            from playwright.sync_api import sync_playwright
            manager = sync_playwright().start()
            browser = manager.chromium.launch()
        with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=False) as client:
            robots = RobotFileParser()
            response = client.get(ROOT_URL + 'robots.txt')
            if response.status_code == 200:
                robots.parse(response.text.splitlines())
            elif response.status_code in (404, 410):
                robots.parse([])
            else:
                raise RuntimeError('Could not check robots.txt. Retry the crawl later.')
            while queue and len(pages) < max_pages and len(seen) < max_pages * 4:
                url = queue.popleft()
                if url in seen:
                    continue
                seen.add(url)
                if not robots.can_fetch(HEADERS['User-Agent'], url):
                    errors.append({'url': url, 'error': 'Disallowed by robots.txt'})
                    continue
                try:
                    if browser:
                        page = browser.new_page(user_agent=HEADERS['User-Agent'])
                        try:
                            # Block subdomains/external pages as navigation targets.
                            page.route('**/*', lambda route: route.abort()
                                if route.request.is_navigation_request() and
                                normalise_url(route.request.url) is None else route.continue_())
                            page.goto(url, wait_until='networkidle', timeout=45000)
                            html, final_url = page.content(), normalise_url(page.url)
                            if final_url is None:
                                raise ValueError('Rendered page left ZAIO.')
                        finally:
                            page.close()
                    else:
                        html, final_url = fetch_html(client, url)
                    record, links = clean_page(html, final_url)
                    # Visit programme/about/contact pages before blogs and event listings.
                    links.sort(key=lambda link: (not any(word in link for word in
                        ('bootcamp', 'course', 'about', 'contact', 'faq')), link))
                    queue.extend(link for link in links if link not in seen)
                    digest = hashlib.sha256(record['text'].encode()).hexdigest()
                    if len(record['text'].split()) >= 30 and digest not in hashes:
                        hashes.add(digest)
                        pages.append(record)
                        print(f'{len(pages):02d}: {final_url}', flush=True)
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append({'url': url, 'error': str(exc)})
                time.sleep(delay)
    finally:
        if browser:
            browser.close()
        if manager:
            manager.stop()
    if not pages:
        raise RuntimeError('No usable pages found. Try --render for JavaScript content.')
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = {'crawled_at_utc': datetime.now(timezone.utc).isoformat(),
                'rendered': render, 'pages': pages, 'errors': errors}
    output.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'Saved {len(pages)} cleaned pages to {output}; {len(errors)} crawl warnings.')
    return snapshot


def website_chunks(pages):
    chunks = []
    for page in pages:
        url = normalise_url(page['url'])
        if url is None:
            raise ValueError('Website snapshot contains a non-ZAIO URL.')
        key = hashlib.sha256(url.encode()).hexdigest()[:16]
        text = page.get('text', '').strip()
        if not text:
            continue
        for number, part in enumerate(split_text(text)):
            title = page.get('title', '').strip()
            content = f'{title}\n{part}' if title else part
            chunks.append(Chunk(f'w{key}-c{number}', None, content, 'Website', url))
    return chunks


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Crawl the public ZAIO website.')
    parser.add_argument('--output', type=Path, default=Path('data/website/pages.json'))
    parser.add_argument('--max-pages', type=int, default=8)
    parser.add_argument('--render', action='store_true', help='Render JavaScript using Playwright.')
    args = parser.parse_args()
    crawl(args.output, args.max_pages, args.render)
