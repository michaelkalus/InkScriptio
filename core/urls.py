from django.urls import path
from django.views.generic import RedirectView
from . import automation_views, share_views, views

app_name = 'core'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('dashboard/processing/', views.dashboard_processing, name='dashboard_processing'),
    path('upload/', views.upload, name='upload'),
    path('transcriptions/', views.transcription_list, name='transcription_list'),
    path('transcriptions/shared/', share_views.shared_with_me, name='shared_with_me'),
    path('transcriptions/<uuid:pk>/', views.transcription_detail, name='transcription_detail'),
    path('transcriptions/<uuid:pk>/audio/', views.transcription_audio, name='transcription_audio'),
    path('transcriptions/<uuid:pk>/shares/', share_views.transcription_shares, name='transcription_shares'),
    path('transcriptions/<uuid:pk>/shares/<uuid:share_id>/update/', share_views.share_update, name='share_update'),
    path('transcriptions/<uuid:pk>/shares/<uuid:share_id>/revoke/', share_views.share_revoke, name='share_revoke'),
    path('transcriptions/<uuid:pk>/leave/', share_views.share_leave, name='share_leave'),
    path('api/share-recipients/', share_views.share_recipients, name='share_recipients'),
    path('transcriptions/<uuid:pk>/delete/', views.transcription_delete, name='transcription_delete'),
    path('transcriptions/<uuid:pk>/delete-media/', views.delete_media_file, name='delete_media_file'),
    path('transcriptions/<uuid:pk>/status/', views.transcription_status, name='transcription_status'),
    path('transcriptions/<uuid:pk>/edit/', views.transcription_edit, name='transcription_edit'),
    path('transcriptions/<uuid:pk>/save/', views.transcription_save, name='transcription_save'),
    path('transcriptions/<uuid:pk>/rename-speaker/', views.transcription_rename_speaker, name='transcription_rename_speaker'),
    path('transcriptions/<uuid:pk>/history/', views.transcription_history, name='transcription_history'),
    path('transcriptions/<uuid:pk>/history/<int:number>/restore/', views.transcription_restore, name='transcription_restore'),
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
    path('settings/transcription/', views.settings_transcription, name='settings_transcription'),
    path('settings/privacy/', views.settings_privacy, name='settings_privacy'),
    path('settings/api-keys/', views.settings_api_keys, name='settings_api_keys'),
    path('settings/api-keys/create/', views.api_key_create, name='api_key_create'),
    path('settings/api-keys/<uuid:pk>/revoke/', views.api_key_revoke, name='api_key_revoke'),
    path('settings/automations/', automation_views.automation_list, name='automation_list'),
    path('settings/automations/new/', automation_views.automation_create, name='automation_create'),
    path('settings/automations/<uuid:pk>/', automation_views.automation_edit, name='automation_edit'),
    path('settings/automations/<uuid:pk>/toggle/', automation_views.automation_toggle, name='automation_toggle'),
    path('settings/automations/<uuid:pk>/delete/', automation_views.automation_delete, name='automation_delete'),
    # Template management
    # Old address of the templates page (bookmarks); the POST-only paths moved without a redirect
    path('templates/', RedirectView.as_view(pattern_name='core:template_list', permanent=True)),
    path('settings/templates/', views.template_list, name='template_list'),
    path('settings/templates/create/', views.template_create, name='template_create'),
    path('settings/templates/<uuid:pk>/edit/', views.template_edit, name='template_edit'),
    path('settings/templates/<uuid:pk>/delete/', views.template_delete, name='template_delete'),
    path('settings/templates/<uuid:pk>/duplicate/', views.template_duplicate, name='template_duplicate'),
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
