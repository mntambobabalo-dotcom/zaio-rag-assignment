import json
from pathlib import Path
import httpx
import pytest
from ai import REFUSAL, validate_answer
from database import KnowledgeBase
from read_pdf import Chunk
from read_website import clean_page, fetch_html, normalise_url, website_chunks


@pytest.mark.parametrize('url', ['https://example.com', 'javascript:alert(1)', 'mailto:a@zaio.io',
    'https://www.zaio.io.evil.test', 'https://www.zaio.io:8443/a', 'https://learn.zaio.io/',
    'https://user:password@www.zaio.io/', '/file.pdf'])
def test_crawl_stays_on_public_main_site(url):
    assert normalise_url(url) is None


def test_canonical_urls():
    assert normalise_url('/about/?utm_source=test#team') == 'https://www.zaio.io/about'
    assert normalise_url('https://zaio.io/') == 'https://www.zaio.io/'


def test_remove_boilerplate_keep_content_and_links():
    page, links = clean_page('''<html><title>Courses</title><header>HEADER</header>
        <nav><a href="/about">NAVIGATION</a></nav><main><h1>Python course</h1>
        <p>Learn Python online.</p><script>BAD SCRIPT</script></main><footer>FOOTER</footer></html>''',
        'https://www.zaio.io/')
    assert page['text'] == 'Python course\nLearn Python online.'
    assert links == ['https://www.zaio.io/about']


def test_redirect_outside_site_not_requested():
    visited = []
    def handler(request):
        visited.append(str(request.url))
        return httpx.Response(302, headers={'location': 'https://example.com/private'})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match='leaves'):
            fetch_html(client, 'https://www.zaio.io/')
    assert visited == ['https://www.zaio.io/']


def test_website_ids_and_metadata():
    pages = [{'url': 'https://www.zaio.io/bootcamps', 'text': ' '.join(['Python'] * 250)},
             {'url': 'https://www.zaio.io/about', 'text': 'Zaio teaches online.'}]
    chunks = website_chunks(pages)
    assert len({c.id for c in chunks}) == len(chunks)
    assert all(c.page is None and c.source == 'Website' and c.url for c in chunks)
    assert chunks[0].text.split()[-35:] == chunks[1].text.split()[:35]


def test_verified_website_citation_comes_from_chunk():
    chunk = Chunk('web1', None, 'Contact hello@zaio.io for help.', 'Website', 'https://www.zaio.io/contact')
    result = validate_answer({'found': True, 'chunk_id': chunk.id,
        'answer': 'hello@zaio.io', 'source': 'https://invented.test'}, [chunk])
    assert result == {'answer': 'hello@zaio.io', 'source': chunk.url}
    assert validate_answer({'found': True, 'chunk_id': 'invented', 'answer': chunk.text}, [chunk]) == {
        'answer': REFUSAL, 'source': None}


def test_combined_index_search_and_reload(tmp_path):
    pages = [{'url': 'https://www.zaio.io/contact', 'title': 'Contact',
              'text': 'Contact Zaio by email at hello@zaio.io. Call 021 300 6808.'}]
    kb = KnowledgeBase.build(Path('data/handbook.pdf'), tmp_path,
                              backend='tfidf', website_pages=pages)
    assert kb.manifest['sources']['Handbook'] > 0
    assert kb.manifest['sources']['Website'] == 1
    assert kb.index.ntotal == sum(kb.manifest['sources'].values())
    assert kb.search('Contact Zaio email')[0][0].source == 'Website'
    assert any(c.page == 16 for c, _ in kb.search('What are the total bootcamp fees?'))
    assert all(c.source == 'Handbook' for c, _ in kb.search('Student handbook fees'))
    restored = KnowledgeBase.load(tmp_path)
    assert restored.search('Contact Zaio email')[0][0].citation == pages[0]['url']


def test_model_prompt_includes_both_source_types(monkeypatch):
    from ai import LLM
    def handler(request):
        body = json.loads(request.content)
        excerpts = json.loads(body['messages'][1]['content'])['excerpts']
        assert {e['source'] for e in excerpts} == {'Handbook', 'Website'}
        assert excerpts[1]['url'] == 'https://www.zaio.io/contact'
        return httpx.Response(200, json={'message': {'content': json.dumps({
            'found': True, 'answer': 'hello@zaio.io', 'chunk_id': 'w1'})}})
    original = httpx.Client
    monkeypatch.setattr('ai.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    chunks = [Chunk('p16-c0', 16, 'Total Fees: R 29,950.'),
              Chunk('w1', None, 'Email hello@zaio.io.', 'Website', 'https://www.zaio.io/contact')]
    assert LLM(provider='ollama').generate('Email?', chunks)['source'] == chunks[1].url


def test_web_api_returns_verified_url(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from main import app, Assistant
    pages = [{'url': 'https://www.zaio.io/contact', 'text': 'Contact Zaio at hello@zaio.io.'}]
    kb = KnowledgeBase.build(Path('data/handbook.pdf'), tmp_path, backend='tfidf', website_pages=pages)
    class ModelDouble:
        def generate(self, question, chunks):
            chunk = next(c for c in chunks if c.source == 'Website')
            return validate_answer({'found': True, 'answer': 'hello@zaio.io', 'chunk_id': chunk.id}, chunks)
    monkeypatch.setattr('main.get_assistant', lambda: Assistant(kb, ModelDouble()))
    with TestClient(app) as client:
        response = client.post('/ask', json={'question': 'Contact Zaio email'})
    assert response.status_code == 200
    assert response.json() == {'answer': 'hello@zaio.io', 'source': pages[0]['url']}


def test_near_equal_keyword_match_keeps_named_course(tmp_path):
    pages = [{'url': 'https://www.zaio.io/programmes/cloud-devops-engineering-bootcamp',
              'title': 'Cloud & DevOps Engineering',
              'text': 'Cloud & DevOps Engineering bootcamp teaches Linux, Docker, Terraform and CI/CD.'}]
    kb = KnowledgeBase.build(Path('data/handbook.pdf'), tmp_path, backend='semantic', website_pages=pages)
    hits = kb.search('Which bootcamp teaches Linux, Docker, Terraform and CI/CD?')
    assert any('Cloud & DevOps Engineering' in c.text for c, _ in hits)


def test_course_question_requests_programme_name(monkeypatch):
    from ai import LLM
    def handler(request):
        body = json.loads(request.content)
        assert 'full programme name' in body['messages'][0]['content']
        return httpx.Response(200, json={'message': {'content': json.dumps({
            'found': True, 'answer': 'Cloud & DevOps Engineering', 'chunk_id': 'course'})}})
    original = httpx.Client
    monkeypatch.setattr('ai.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    chunk = Chunk('course', None, 'Cloud & DevOps Engineering teaches Linux.',
                  'Website', 'https://www.zaio.io/programmes/cloud-devops-engineering-bootcamp')
    result = LLM(provider='ollama').generate('Which bootcamp teaches Linux?', [chunk])
    assert result['answer'] == 'Cloud & DevOps Engineering'


def test_programme_name_reordering_restores_exact_source_label():
    chunk = Chunk('course', None, 'Cloud & DevOps Engineering\nLearn Linux and Docker.',
                  'Website', 'https://www.zaio.io/programmes/cloud-devops-engineering-bootcamp')
    output = {'found': True, 'answer': 'DevOps & Cloud Engineering', 'chunk_id': 'course'}
    assert validate_answer(output, [chunk], 'Which bootcamp teaches Linux?')['answer'] == 'Cloud & DevOps Engineering'
    assert validate_answer(output, [chunk])['answer'] == REFUSAL
    assert validate_answer({**output, 'answer': 'Cloud Security Engineering'}, [chunk],
                           'Which bootcamp teaches Linux?')['answer'] == REFUSAL
