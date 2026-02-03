# Generated manually - create default global summary templates
from django.db import migrations
import uuid


def create_default_templates(apps, schema_editor):
    """Create 3 default global templates."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')

    templates = [
        {
            'id': uuid.uuid4(),
            'name': 'Meeting Notes',
            'description': 'Structured meeting summary with action items and decisions',
            'system_prompt': (
                'You are an expert meeting assistant. Your task is to create clear, '
                'structured meeting notes from transcripts. Focus on:\n'
                '- Key decisions made\n'
                '- Action items with owners\n'
                '- Important discussion points\n'
                '- Next steps\n\n'
                'Use bullet points and clear headings. Be concise but complete.'
            ),
            'user_prompt_template': (
                'Please create structured meeting notes from this transcript:\n\n'
                '{transcript}\n\n'
                'Format:\n'
                '## Summary\n'
                '[Brief overview]\n\n'
                '## Key Decisions\n'
                '- [Decision 1]\n\n'
                '## Action Items\n'
                '- [Action] - [Owner]\n\n'
                '## Discussion Points\n'
                '- [Point 1]\n\n'
                '## Next Steps\n'
                '- [Step 1]'
            ),
            'scope': 'global',
            'owner': None,
            'is_default': True,
            'sort_order': 1,
        },
        {
            'id': uuid.uuid4(),
            'name': 'Executive Summary',
            'description': 'Concise high-level summary suitable for executives',
            'system_prompt': (
                'You are a business communication expert. Create executive-level summaries '
                'that are:\n'
                '- Concise and to the point\n'
                '- Focused on outcomes and impact\n'
                '- Written in professional language\n'
                '- Highlighting key insights and recommendations\n\n'
                'Avoid technical jargon and unnecessary details.'
            ),
            'user_prompt_template': (
                'Create an executive summary from this transcript:\n\n'
                '{transcript}\n\n'
                'Keep it under 250 words. Focus on:\n'
                '1. Main topic/purpose\n'
                '2. Key outcomes\n'
                '3. Critical action items\n'
                '4. Business impact'
            ),
            'scope': 'global',
            'owner': None,
            'is_default': False,
            'sort_order': 2,
        },
        {
            'id': uuid.uuid4(),
            'name': 'Key Points',
            'description': 'Simple bullet-point list of main topics discussed',
            'system_prompt': (
                'You are a content summarization expert. Extract the main points from '
                'transcripts in a simple, easy-to-scan format. Each point should be:\n'
                '- One clear sentence\n'
                '- Focused on a single topic\n'
                '- Actionable or informative\n\n'
                'Avoid redundancy and keep it concise.'
            ),
            'user_prompt_template': (
                'Extract the key points from this transcript as a bullet list:\n\n'
                '{transcript}\n\n'
                'Format:\n'
                '- [Key point 1]\n'
                '- [Key point 2]\n'
                '- [Key point 3]\n'
                '...\n\n'
                'Aim for 5-10 points maximum.'
            ),
            'scope': 'global',
            'owner': None,
            'is_default': False,
            'sort_order': 3,
        },
    ]

    for template_data in templates:
        SummaryTemplate.objects.create(**template_data)


def reverse_default_templates(apps, schema_editor):
    """Remove default templates."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')
    SummaryTemplate.objects.filter(
        scope='global',
        name__in=['Meeting Notes', 'Executive Summary', 'Key Points']
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0017_add_summary_templates'),
    ]

    operations = [
        migrations.RunPython(create_default_templates, reverse_default_templates),
    ]
