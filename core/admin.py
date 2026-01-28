from django.contrib import admin
from .models import MediaFile, Transcription, AIToolResult


@admin.register(MediaFile)
class MediaFileAdmin(admin.ModelAdmin):
    list_display = ['original_filename', 'owner', 'mime_type', 'file_size', 'created_at']
    list_filter = ['mime_type', 'created_at']
    search_fields = ['original_filename', 'owner__username']
    readonly_fields = ['id', 'created_at']


@admin.register(Transcription)
class TranscriptionAdmin(admin.ModelAdmin):
    list_display = ['media_file', 'status', 'whisper_model', 'language', 'created_at']
    list_filter = ['status', 'whisper_model', 'language', 'created_at']
    search_fields = ['media_file__original_filename', 'text']
    readonly_fields = ['id', 'created_at', 'processing_started_at', 'completed_at']


@admin.register(AIToolResult)
class AIToolResultAdmin(admin.ModelAdmin):
    list_display = ['transcription', 'tool_type', 'llm_provider', 'created_at']
    list_filter = ['tool_type', 'llm_provider', 'created_at']
    readonly_fields = ['id', 'created_at']
