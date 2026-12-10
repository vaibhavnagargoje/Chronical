"""
Try the knowledge index from the command line.

  python manage.py kb_search "irrigated area" --district gadchiroli
  python manage.py kb_search "sugarcane farming" -k 10
  python manage.py kb_search "Hurda" --kind narrative --app culture
"""
import textwrap

from django.core.management.base import BaseCommand

from charthandler.chapters import DEFAULT_STATE_SLUG
from knowledge.retrieval import search

from ._console import tolerate_console_encoding


class Command(BaseCommand):
    help = 'Search the knowledge index (hybrid dense + BM25).'

    def add_arguments(self, parser):
        parser.add_argument('query')
        parser.add_argument('--state', default=DEFAULT_STATE_SLUG)
        parser.add_argument('--district', action='append', help='District slug (repeatable). Default: all districts.')
        parser.add_argument('--app', action='append', choices=['culture', 'statistic', 'home', 'glossary'])
        parser.add_argument('--chapter', action='append', help='Chapter slug (repeatable)')
        parser.add_argument('--kind', action='append', choices=['narrative', 'chart', 'profile', 'glossary'])
        parser.add_argument('--boost', help="Rank this chapter higher, as 'app/chapter-slug'")
        parser.add_argument('--min-similarity', type=float, help='Drop hits less similar than this (cosine)')
        parser.add_argument('-k', type=int, default=8)

    def handle(self, *args, **options):
        tolerate_console_encoding()
        boost = tuple(options['boost'].split('/', 1)) if options['boost'] else None
        hits = search(
            options['query'],
            state=options['state'],
            districts=options['district'],
            apps=options['app'],
            chapters=options['chapter'],
            kinds=options['kind'],
            k=options['k'],
            boost_chapter=boost,
            min_similarity=options['min_similarity'],
        )
        if not hits:
            self.stdout.write('No results.')
        for rank, hit in enumerate(hits, 1):
            p = hit.payload
            where = p.get('district_name') or 'all districts'
            self.stdout.write(self.style.MIGRATE_HEADING(
                f'{rank}. [{p.get("kind")}] {where} | {" > ".join(p.get("breadcrumb") or [])}  (score {hit.score:.3f}, similarity {hit.similarity:.3f})'
            ))
            if p.get('url'):
                self.stdout.write(f'   {p["url"]}')
            snippet = ' '.join(hit.text.split())[:300]
            self.stdout.write(textwrap.indent(textwrap.fill(snippet, 100), '   '))
