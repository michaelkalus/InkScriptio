from django.urls import path

from core.consumers import LiveTranscriptionConsumer

websocket_urlpatterns = [
    path('ws/live-transcription/', LiveTranscriptionConsumer.as_asgi()),
]
