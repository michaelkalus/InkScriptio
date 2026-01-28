from django import forms
from .models import Transcription


class UploadForm(forms.Form):
    file = forms.FileField(
        widget=forms.FileInput(attrs={
            'accept': 'audio/*,video/*',
            'class': 'block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100'
        })
    )
    language = forms.ChoiceField(
        choices=Transcription.Language.choices,
        initial=Transcription.Language.CZECH,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500'
        })
    )
    whisper_model = forms.ChoiceField(
        choices=Transcription.WhisperModel.choices,
        initial=Transcription.WhisperModel.BASE,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-lg border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500'
        })
    )
