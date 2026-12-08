from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('dashboard/processing/', views.dashboard_processing, name='dashboard_processing'),
    path('upload/', views.upload, name='upload'),
    path('transcriptions/', views.transcription_list, name='transcription_list'),
    path('transcriptions/<uuid:pk>/', views.transcription_detail, name='transcription_detail'),
    path('transcriptions/<uuid:pk>/delete/', views.transcription_delete, name='transcription_delete'),
    path('transcriptions/<uuid:pk>/delete-media/', views.delete_media_file, name='delete_media_file'),
    path('transcriptions/<uuid:pk>/status/', views.transcription_status, name='transcription_status'),
    path('transcriptions/<uuid:pk>/edit/', views.transcription_edit, name='transcription_edit'),
    path('transcriptions/<uuid:pk>/save/', views.transcription_save, name='transcription_save'),
    path('transcriptions/<uuid:pk>/rename-speaker/', views.transcription_rename_speaker, name='transcription_rename_speaker'),
    path('transcriptions/<uuid:pk>/toggle-flag/', views.transcription_toggle_flag, name='transcription_toggle_flag'),
    path('transcriptions/<uuid:pk>/cancel/', views.transcription_cancel, name='transcription_cancel'),
    path('transcriptions/<uuid:pk>/retry-chunk/<int:chunk_index>/', views.retry_failed_chunk, name='retry_failed_chunk'),
    # Summary endpoints
    path('transcriptions/<uuid:pk>/generate-summary/', views.generate_summary, name='generate_summary'),
    path('transcriptions/<uuid:pk>/summaries/', views.get_summaries, name='get_summaries'),
    path('transcriptions/<uuid:pk>/summaries/<uuid:summary_id>/', views.delete_summary, name='delete_summary'),
    # Export endpoints
    path('transcriptions/<uuid:pk>/export/<str:format>/', views.export_transcription, name='export_transcription'),
    path('transcriptions/<uuid:pk>/summaries/<uuid:summary_id>/export/<str:format>/', views.export_summary, name='export_summary'),
    path('about/', views.about, name='about'),
    path('settings/', views.user_settings, name='user_settings'),
    path('settings/api-keys/create/', views.api_key_create, name='api_key_create'),
    path('settings/api-keys/<uuid:pk>/revoke/', views.api_key_revoke, name='api_key_revoke'),
    # Template management
    path('templates/', views.template_list, name='template_list'),
    path('templates/create/', views.template_create, name='template_create'),
    path('templates/<uuid:pk>/edit/', views.template_edit, name='template_edit'),
    path('templates/<uuid:pk>/delete/', views.template_delete, name='template_delete'),
    path('templates/<uuid:pk>/duplicate/', views.template_duplicate, name='template_duplicate'),
    # Live recording
    path('record/', views.record, name='record'),
    path('record/upload/', views.record_upload, name='record_upload'),
    # Files management
    path('files/', views.files_list, name='files_list'),
    path('files/upload/', views.file_upload, name='file_upload'),
    path('files/<uuid:pk>/row/', views.file_row_partial, name='file_row_partial'),
    path('files/<uuid:pk>/rename/', views.file_rename, name='file_rename'),
    path('files/<uuid:pk>/stream/', views.file_stream, name='file_stream'),
    path('files/<uuid:pk>/download/', views.file_download, name='file_download'),
    path('files/<uuid:pk>/extract-audio/', views.file_extract_audio, name='file_extract_audio'),
    path('files/<uuid:pk>/download-extraction/', views.file_download_extraction, name='file_download_extraction'),
    path('files/<uuid:pk>/delete/', views.file_delete, name='file_delete'),
    path('files/<uuid:pk>/create-transcription/', views.file_create_transcription, name='file_create_transcription'),
    # Tag management
    path('transcriptions/<uuid:pk>/add-tag/', views.transcription_add_tag, name='transcription_add_tag'),
    path('transcriptions/<uuid:pk>/remove-tag/', views.transcription_remove_tag, name='transcription_remove_tag'),
    path('api/tags/autocomplete/', views.tag_autocomplete, name='tag_autocomplete'),
]
