# Generated manually - create default global templates
from django.db import migrations


def create_default_templates(apps, schema_editor):
    """Create 3 default global templates according to spec."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')

    templates = [
        {
            'name': 'Meeting Summary (Structured)',
            'prompt': """Analyze this meeting transcript and provide a structured summary with the following:

1. Meeting Overview
   - Meeting date and duration
   - List of participants (if mentioned)
   - Main objectives discussed

2. Key Decisions
   - Document all final decisions made
   - Include any deadlines or timelines established
   - Note any budgets or resources allocated

3. Action Items
   - List each action item with:
     * Assigned owner
     * Due date (if specified)
     * Dependencies or prerequisites
     * Current status (if mentioned)

4. Discussion Topics
   - Summarize main points for each topic
   - Highlight any challenges or risks identified
   - Note any unresolved questions requiring follow-up

5. Next Steps
   - Upcoming milestones
   - Scheduled follow-up meetings
   - Required preparations for next discussion

ROLE: You are a professional meeting analyst focused on extracting actionable insights.

FORMAT: Present the information in clear sections with bullet points for easy scanning.
Keep descriptions concise but include specific details like names, dates, and numbers when mentioned.

If any of these elements are not discussed in the meeting, note their absence rather than making assumptions."""
        },
        {
            'name': 'Obecné shrnutí',
            'prompt': """ROLE: Jste expert na analýzu a sumarizaci textů.

ÚKOL: Vytvořte stručné shrnutí následující transkripce v češtině.

OBSAH:
- Hlavní témata (3-5 bodů)
- Klíčové myšlenky a závěry
- Důležité zmínky (jména, data, čísla)

FORMAT: Použijte odrážky pro přehlednost. Buďte struční ale konkrétní."""
        },
        {
            'name': 'Obchodní schůzka',
            'prompt': """ROLE: Jste obchodní asistent specializující se na analýzu sales meetingů.

ÚKOL: Analyzujte tuto transkripci obchodní schůzky:

1. SHRNUTÍ SCHŮZKY
   - Účastníci a jejich role
   - Téma a cíl

2. OBCHODNÍ PŘÍLEŽITOSTI
   - Potřeby klienta
   - Nabízená řešení

3. DOHODNUTÉ KROKY
   - Konkrétní akce (kdo, co, kdy)
   - Follow-up aktivity

4. DALŠÍ POSTUP
   - Očekávané termíny
   - Rizika a výhrady

FORMAT: Strukturovaný text s čísly a odrážkami."""
        }
    ]

    for template_data in templates:
        SummaryTemplate.objects.create(
            name=template_data['name'],
            prompt=template_data['prompt'],
            is_global=True,
            owner=None
        )


def reverse_templates(apps, schema_editor):
    """Delete the default templates."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')
    SummaryTemplate.objects.filter(is_global=True, owner__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0017_add_summary_templates'),
    ]

    operations = [
        migrations.RunPython(create_default_templates, reverse_templates),
    ]
