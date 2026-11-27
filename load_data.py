"""Build one index from the handbook and the saved website crawl."""
from pathlib import Path
import argparse
import json
from dotenv import load_dotenv
from database import KnowledgeBase

if __name__ == '__main__':
    load_dotenv()
    parser = argparse.ArgumentParser(description='Build combined handbook and website embeddings.')
    parser.add_argument('--pdf', type=Path, default=Path('data/handbook.pdf'))
    parser.add_argument('--website', type=Path, default=Path('data/website/pages.json'))
    parser.add_argument('--handbook-only', action='store_true', help='Run the previous PDF-only practical.')
    parser.add_argument('--index', type=Path, default=Path('data/index'))
    parser.add_argument('--backend', choices=['semantic', 'tfidf'], default='semantic')
    args = parser.parse_args()
    pages = None if args.handbook_only else json.loads(args.website.read_text(encoding='utf-8'))['pages']
    if pages is not None and not pages:
        parser.error('The website snapshot has no pages. Run read_website.py first.')
    knowledge = KnowledgeBase.build(args.pdf, args.index, backend=args.backend, website_pages=pages)
    print(json.dumps(knowledge.manifest, indent=2))
