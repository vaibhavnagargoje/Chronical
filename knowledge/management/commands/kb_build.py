"""
Build or update the knowledge index for one state.

  python manage.py kb_build --state maharashtra --dry-run
  python manage.py kb_build --state maharashtra --district gadchiroli
  python manage.py kb_build --state maharashtra
  python manage.py kb_build --state maharashtra --source statistic.chapter

Re-running is cheap: only chunks whose text changed are embedded again.
"""
import time
import traceback
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from charthandler.chapters import DEFAULT_STATE_SLUG
from home.models import District, State
from knowledge.indexer import index_document, mark_error, prepare_chunks, remove_source
from knowledge.models import IndexedSource
from knowledge.sources import all_adapters, get_adapter

from ._console import tolerate_console_encoding

PROGRESS_EVERY = 25


class Command(BaseCommand):
    help = 'Index culture/statistic chapters, district profiles and glossary terms into Qdrant.'

    def add_arguments(self, parser):
        parser.add_argument('--state', default=DEFAULT_STATE_SLUG, help='State slug (default: %(default)s)')
        parser.add_argument('--district', help='Only this district (slug)')
        parser.add_argument(
            '--source', action='append', choices=[a.source_type for a in all_adapters()],
            help='Only these source types (repeatable). Default: all.',
        )
        parser.add_argument('--limit', type=int, help='At most N documents per source type (for testing)')
        parser.add_argument('--dry-run', action='store_true', help='Build and chunk only: no model, no Qdrant, no DB writes')
        parser.add_argument('--recreate', action='store_true', help='Delete the whole collection and index tables first (ALL states), then rebuild this one')

    def handle(self, *args, **options):
        tolerate_console_encoding()
        try:
            state = State.objects.get(slug=options['state'])
        except State.DoesNotExist:
            raise CommandError(f"State '{options['state']}' not found.")
        district = None
        if options['district']:
            district = District.objects.filter(state=state, slug=options['district']).first()
            if district is None:
                raise CommandError(f"District '{options['district']}' not found in {state.name}.")

        dry_run = options['dry_run']
        adapters = [get_adapter(s) for s in options['source']] if options['source'] else all_adapters()

        embedder = None
        if not dry_run:
            from knowledge.embedding import get_embedder
            from knowledge.store import qdrant as store

            self.stdout.write('Loading embedding model…')
            embedder = get_embedder()
            self.stdout.write(f'  {embedder.model_name} on {embedder.device} (dim {embedder.dim})')
            if options['recreate']:
                IndexedSource.objects.all().delete()
            collection = store.ensure_collection(embedder.dim, recreate=options['recreate'])
            self.stdout.write(f'  Qdrant collection: {collection}')

        scope = f'{state.name}' + (f' / {district.name}' if district else '')
        self.stdout.write(self.style.MIGRATE_HEADING(f'Indexing {scope}{" (dry run)" if dry_run else ""}'))
        grand = Counter()
        diagnostics = Counter()
        started = time.monotonic()
        for adapter in adapters:
            totals = self._run_adapter(adapter, state, district, options['limit'], embedder, diagnostics)
            grand.update(totals)

        elapsed = time.monotonic() - started
        self.stdout.write(self.style.MIGRATE_HEADING('Total'))
        self._write_totals(grand, dry_run)
        self.stdout.write(f'  time: {elapsed:.0f}s')
        self._write_diagnostics(diagnostics)

    def _run_adapter(self, adapter, state, district, limit, embedder, diagnostics):
        keys = list(adapter.iter_keys(state=state, district=district))
        if limit:
            keys = keys[:limit]
        self.stdout.write(f'{adapter.source_type}: {len(keys)} documents')
        totals = Counter()
        started = time.monotonic()
        for n, key in enumerate(keys, 1):
            try:
                doc = adapter.build(key)
                if doc is None:
                    if embedder is not None:
                        remove_source(key)
                    totals['removed'] += 1
                    continue
                diagnostics.update(doc.stats)
                totals['docs'] += 1
                if embedder is None:
                    chunks = prepare_chunks(doc)
                    totals['chunks'] += len(chunks)
                    totals['tokens'] += sum(c.tokens for c in chunks)
                    totals.update(f'kind:{c.kind}' for c in chunks)
                else:
                    result = index_document(doc, embedder)
                    totals['chunks'] += result.chunks
                    totals['embedded'] += result.embedded
                    totals['kept'] += result.kept
                    totals['deleted'] += result.deleted
                    totals['tokens'] += result.tokens
            except Exception as exc:
                totals['errors'] += 1
                self.stderr.write(self.style.ERROR(f'  {key}: {exc}'))
                if embedder is not None:
                    mark_error(key, adapter.source_type, traceback.format_exc())
            if n % PROGRESS_EVERY == 0 or n == len(keys):
                rate = totals['embedded'] / max(time.monotonic() - started, 1e-6)
                self.stdout.write(
                    f'  {n}/{len(keys)} docs, {totals["chunks"]} chunks'
                    + (f', {totals["embedded"]} embedded ({rate:.1f}/s)' if embedder else '')
                )
        self._write_totals(totals, embedder is None)
        return totals

    def _write_totals(self, totals, dry_run):
        line = f'  docs {totals["docs"]}, chunks {totals["chunks"]}, ~{totals["tokens"]:,} tokens'
        if dry_run:
            kinds = ', '.join(f'{k[5:]} {v}' for k, v in sorted(totals.items()) if k.startswith('kind:'))
            line += f' ({kinds})' if kinds else ''
        else:
            line += f' | embedded {totals["embedded"]}, kept {totals["kept"]}, deleted {totals["deleted"]}'
        if totals['removed']:
            line += f', removed {totals["removed"]}'
        if totals['errors']:
            line += self.style.ERROR(f', errors {totals["errors"]}')
        self.stdout.write(line)

    def _write_diagnostics(self, diagnostics):
        simple = {k: v for k, v in diagnostics.items() if k.count(':') <= 1}
        if simple:
            self.stdout.write(self.style.MIGRATE_HEADING('Diagnostics'))
            for key, value in sorted(simple.items()):
                self.stdout.write(f'  {key}: {value}')
        no_model = Counter({k.split(':', 2)[2]: v for k, v in diagnostics.items() if k.startswith('chart_card:no_model:')})
        if no_model:
            self.stdout.write('  Chart templates whose data model is not in DATA_MODEL_REGISTRY:')
            for slug, count in no_model.most_common():
                self.stdout.write(f'    {slug}: {count} chart blocks')
        missing = Counter({k.split(':', 2)[2]: v for k, v in diagnostics.items() if k.startswith('chart_card:no_data:')})
        if missing:
            self.stdout.write('  Chart cards skipped for lack of district data (top 15 templates):')
            for slug, count in missing.most_common(15):
                self.stdout.write(f'    {slug}: {count} districts')
