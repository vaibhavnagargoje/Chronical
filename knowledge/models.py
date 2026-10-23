from django.db import models


class IndexedSource(models.Model):
    """
    One source document in the knowledge index (a chapter, a district profile
    or a glossary term) and the state of its last indexing run.
    """

    STATUS_OK = 'ok'
    STATUS_EMPTY = 'empty'
    STATUS_ERROR = 'error'
    STATUS_CHOICES = [
        (STATUS_OK, 'Indexed'),
        (STATUS_EMPTY, 'No content'),
        (STATUS_ERROR, 'Error'),
    ]

    source_type = models.CharField(max_length=40, db_index=True)
    source_key = models.CharField(max_length=191, unique=True, help_text="e.g. 'statistic.chapter:412'")
    state = models.ForeignKey('home.State', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    district = models.ForeignKey('home.District', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    app = models.CharField(max_length=20, blank=True, default='')
    chapter_slug = models.CharField(max_length=200, blank=True, default='')
    title = models.CharField(max_length=500, blank=True, default='')
    url = models.CharField(max_length=500, blank=True, default='')
    content_hash = models.CharField(max_length=64, blank=True, default='')
    chunk_count = models.PositiveIntegerField(default=0)
    embed_model = models.CharField(max_length=100, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_OK)
    error = models.TextField(blank=True, default='')
    indexed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['source_key']
        verbose_name = 'Indexed source'

    def __str__(self):
        return self.source_key


class Chunk(models.Model):
    """One embedded piece of an indexed source. Its id is also the Qdrant point id."""

    id = models.UUIDField(primary_key=True, editable=False)
    source = models.ForeignKey(IndexedSource, on_delete=models.CASCADE, related_name='chunks')
    ordinal = models.PositiveIntegerField()
    kind = models.CharField(max_length=20)
    section_path = models.CharField(max_length=1000, blank=True, default='')
    anchor = models.CharField(max_length=200, blank=True, default='')
    text = models.TextField()
    embed_hash = models.CharField(max_length=64, db_index=True)
    payload_hash = models.CharField(max_length=64)
    token_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['source', 'ordinal']

    def __str__(self):
        return f'{self.source.source_key} #{self.ordinal}'
