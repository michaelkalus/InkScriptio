from django.urls import path

from core.api_v1 import jobs, read, search

urlpatterns = [
    path('openapi.json', read.openapi, name='api_v1_openapi'),
    path('me', read.me, name='api_v1_me'),
    path('transcriptions', read.transcription_list,
         name='api_v1_transcriptions'),
    path('transcriptions/<str:pk>', read.transcription_detail,
         name='api_v1_transcription'),
    path('transcriptions/<str:pk>/content', read.transcription_content,
         name='api_v1_transcription_content'),
    path('search', search.search, name='api_v1_search'),
    path('recordings', jobs.upload_recording, name='api_v1_recordings'),
    path('jobs/<str:job_id>', jobs.job_status, name='api_v1_job'),
]
