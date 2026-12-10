"""Compare what exists in the database with what is in the knowledge index."""
from django.core.management.base import BaseCommand
from django.db.models import Count, Sum

from charthandler.chapters import DEFAULT_STATE_SLUG
from home.models import State
from knowledge.models import IndexedSource
from knowledge.sources import all_adapters

from ._console import tolerate_console_encoding


class Command(BaseCommand):
    help = 'Show index coverage per source type, Qdrant point counts and indexing errors.'

    def add_arguments(self, parser):
        parser.add_argument('--state', default=DEFAULT_STATE_SLUG)

    def handle(self, *args, **options):
        tolerate_console_encoding()
        state = State.objects.get(slug=options['state'])
        indexed = {
            row['source_type']: row
            for row in IndexedSource.objects.values('source_type').annotate(n=Count('pk'), chunks=Sum('chunk_count'))
        }
        try:
            from knowledge.store import qdrant as store
            points = {a.source_type: store.count_points(source_type=[a.source_type]) for a in all_adapters()}
        except Exception as exc:
            self.stderr.write(self.style.WARNING(f'Qdrant unavailable: {exc}'))
            points = {}

        self.stdout.write(f'{"source type":<20}{"in DB":>8}{"indexed":>9}{"chunks":>9}{"points":>9}')
        for adapter in all_adapters():
            in_db = sum(1 for _ in adapter.iter_keys(state=state))
            row = indexed.get(adapter.source_type, {})
            self.stdout.write(
                f'{adapter.source_type:<20}{in_db:>8}{row.get("n", 0):>9}{row.get("chunks") or 0:>9}'
                f'{points.get(adapter.source_type, "-"):>9}'
            )

        statuses = IndexedSource.objects.values('status').annotate(n=Count('pk'))
        self.stdout.write('status: ' + ', '.join(f'{s["status"]} {s["n"]}' for s in statuses))
        errors = IndexedSource.objects.filter(status=IndexedSource.STATUS_ERROR)[:10]
        for source in errors:
            last_line = source.error.strip().splitlines()[-1] if source.error.strip() else ''
            self.stdout.write(self.style.ERROR(f'  {source.source_key}: {last_line}'))
