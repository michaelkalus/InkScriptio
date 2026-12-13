from django.urls import path

from core.api_v1 import read

urlpatterns = [
    path('me', read.me, name='api_v1_me'),
    path('transcriptions', read.transcription_list,
         name='api_v1_transcriptions'),
]
