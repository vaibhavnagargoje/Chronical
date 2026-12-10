from django.contrib import admin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    can_delete = False
    fields = ('role', 'content', 'scope', 'grounded', 'model', 'latency_ms', 'error', 'created_at')
    readonly_fields = fields


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'district', 'created_at', 'updated_at')
    list_filter = ('state', 'district')
    inlines = [MessageInline]

    def has_add_permission(self, request):
        return False


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'role', 'content', 'scope', 'grounded', 'model', 'latency_ms')
    list_filter = ('role', 'scope', 'grounded', 'model')
    search_fields = ('content',)
    readonly_fields = [f.name for f in Message._meta.fields]

    def has_add_permission(self, request):
        return False
