from django.contrib import admin

from .models import Chunk, IndexedSource


class ReadOnlyAdmin(admin.ModelAdmin):
    """The index is written by kb_build only."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(IndexedSource)
class IndexedSourceAdmin(ReadOnlyAdmin):
    list_display = ('source_key', 'source_type', 'district', 'title', 'status', 'chunk_count', 'indexed_at')
    list_filter = ('source_type', 'status', 'state')
    search_fields = ('source_key', 'title')


@admin.register(Chunk)
class ChunkAdmin(ReadOnlyAdmin):
    list_display = ('source', 'ordinal', 'kind', 'section_path', 'token_count')
    list_filter = ('kind', 'source__source_type')
    search_fields = ('text', 'section_path', 'source__source_key')
    list_select_related = ('source',)
