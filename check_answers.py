"""Record retrieval and optional real LLM responses for both knowledge sources."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
from dotenv import load_dotenv
from ai import LLM, ProviderError, REFUSAL
from database import KnowledgeBase
from main import Assistant


def run(live=False, output=Path('results/check_results.json'), index=Path('data/index')):
    load_dotenv()
    kb = KnowledgeBase.load(index)
    assistant = Assistant(kb, LLM())
    results = []
    for case in json.loads(Path('questions.json').read_text()):
        hits = kb.search(case['question'])
        row = {**case, 'retrieved_sources': list(dict.fromkeys(c.citation for c, _ in hits)),
               'retrieved_chunks': [{'source': c.source, 'page': c.page, 'url': c.url,
                                     'chunk_id': c.id, 'score': round(s, 6)} for c, s in hits],
               'generated_answer': None, 'returned_source': None,
               'status': 'NOT_RUN_LLM' if hits else 'REFUSED_WITHOUT_LLM'}
        if not hits:
            row['generated_answer'] = REFUSAL
        elif live:
            try:
                response = assistant.ask(case['question'])
                row.update(generated_answer=response['answer'],
                           returned_source=response['source'], status='LIVE_RESPONSE',
                           model_output=getattr(assistant.llm, 'last_output', None))
            except ProviderError as exc:
                row.update(status='PROVIDER_ERROR', error=str(exc))
        if row['generated_answer'] is not None:
            refused = row['generated_answer'] == REFUSAL
            if case['category'] == 'Unknown':
                row['passed'] = refused and row['returned_source'] is None
            else:
                answer = row['generated_answer'].lower()
                citation_ok = (row['returned_source'] == case.get('expected_source')
                               if case.get('expected_source') else
                               row['returned_source'] in row['retrieved_sources'])
                row['passed'] = (not refused and citation_ok and
                    all(term.lower() in answer for term in case.get('answer_contains', [])))
        else:
            row['passed'] = None
        results.append(row)
        print(f"{len(results):02d}: {row['status']} pass={row['passed']} — {case['question']}", flush=True)
    report = {'run_at_utc': datetime.now(timezone.utc).isoformat(),
              'live_requested': live, 'model': assistant.llm.model if live else None,
              'provider': assistant.llm.provider if live else None,
              'note': 'Answers are actual outputs when LIVE_RESPONSE is recorded. '
                      'Keyword and source checks do not replace manual factual review.',
              'index': kb.manifest, 'cases': results}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'{len(results)} cases written to {output}')
    if live and any(r['status'] == 'PROVIDER_ERROR' or r['passed'] is False for r in results):
        raise SystemExit('Evaluation has failed cases. See report.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', type=Path, default=Path('results/check_results.json'))
    parser.add_argument('--index', type=Path, default=Path('data/index'))
    args = parser.parse_args()
    run(args.live, args.output, args.index)
