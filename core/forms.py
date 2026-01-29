from django import forms
from .models import Transcription


class UploadForm(forms.Form):
    file = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={
            'accept': 'audio/*,video/*',
            'class': 'block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100',
            'required': 'required'
        })
    )
    url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={
            'placeholder': 'https://example.com/audio.mp3',
            'class': 'block w-full rounded-md border-0 py-1.5 pl-3 text-gray-900 shadow-sm ring-1 ring-inset ring-gray-300 placeholder:text-gray-400 focus:ring-2 focus:ring-inset focus:ring-blue-600 sm:text-sm sm:leading-6'
        })
    )
    language = forms.ChoiceField(
        choices=Transcription.Language.choices,
        initial=Transcription.Language.CZECH,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-md border-0 py-1.5 text-gray-900 shadow-sm ring-1 ring-inset ring-gray-300 focus:ring-2 focus:ring-inset focus:ring-blue-600 sm:max-w-xs sm:text-sm sm:leading-6'
        })
    )
    processing_strategy = forms.ChoiceField(
        choices=Transcription.Strategy.choices,
        initial=Transcription.Strategy.LOCAL,
        widget=forms.RadioSelect(attrs={
            'class': 'h-4 w-4 border-gray-300 text-blue-600 focus:ring-blue-600'
        })
    )
    whisper_model = forms.ChoiceField(
        # We load all choices here, but frontend will filter them
        choices=Transcription.WhisperModel.choices,
        initial=Transcription.WhisperModel.BASE,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-md border-0 py-1.5 text-gray-900 shadow-sm ring-1 ring-inset ring-gray-300 focus:ring-2 focus:ring-inset focus:ring-blue-600 sm:max-w-xs sm:text-sm sm:leading-6'
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # We don't need grouping here anymore as JS will handle visibility


    def clean(self):
        cleaned_data = super().clean()
        file = cleaned_data.get('file')
        url = cleaned_data.get('url')

        if not file and not url:
            raise forms.ValidationError(
                'Please provide either a file upload or a URL to download from.'
            )

        if file and url:
            raise forms.ValidationError(
                'Please provide either a file upload or a URL, not both.'
            )

        return cleaned_data
