import uuid

from django.db import models


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_key = models.CharField(max_length=40, blank=True, default='', db_index=True)
    state = models.ForeignKey('home.State', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    district = models.ForeignKey('home.District', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.district or "-"} · {self.created_at:%Y-%m-%d %H:%M}'


class Message(models.Model):
    USER = 'user'
    ASSISTANT = 'assistant'
    ROLE_CHOICES = [(USER, 'User'), (ASSISTANT, 'Assistant')]

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    scope = models.CharField(max_length=10, blank=True, default='')
    context = models.JSONField(default=dict, blank=True)    # page: state, district, app, chapter
    sources = models.JSONField(default=list, blank=True)    # cited sources shown to the user
    tool_calls = models.JSONField(default=list, blank=True)
    model = models.CharField(max_length=100, blank=True, default='')
    grounded = models.BooleanField(null=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'{self.role}: {self.content[:60]}'
