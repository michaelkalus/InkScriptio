# Generated manually - replace default global templates with purpose-based templates
from django.db import migrations


def replace_templates(apps, schema_editor):
    """Replace old global templates with new purpose-based templates."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')

    # Delete old global templates (created in 0018)
    SummaryTemplate.objects.filter(is_global=True, owner__isnull=True).delete()

    # Create new purpose-based templates
    templates = [
        {
            'name': 'Key Points & Actions',
            'prompt': (
                'You are an expert analyst. Extract the most important information '
                'from this transcript.\n'
                '\n'
                'OUTPUT STRUCTURE:\n'
                '1. KEY POINTS — The 3-7 most important things discussed or stated. '
                'Each point should be specific and actionable, not vague. Include names, '
                'numbers, dates when mentioned.\n'
                '\n'
                '2. DECISIONS — Any decisions that were made or conclusions reached. '
                'If none, omit this section.\n'
                '\n'
                '3. ACTION ITEMS — Tasks, follow-ups, or next steps. For each: what '
                'needs to be done, who is responsible (if mentioned), and by when '
                '(if mentioned). If none, omit this section.\n'
                '\n'
                'RULES:\n'
                '- Respond in the SAME LANGUAGE as the transcript\n'
                '- Be specific: "Revenue grew 15% in Q3" not "Financial results were discussed"\n'
                '- Omit sections that don\'t apply (e.g. no action items in a lecture)\n'
                '- Keep it scannable — bullet points, no long paragraphs'
            ),
        },
        {
            'name': 'Comprehensive Summary',
            'prompt': (
                'You are an expert analyst. Create a thorough summary that captures '
                'the full content and context of this transcript.\n'
                '\n'
                'OUTPUT STRUCTURE:\n'
                '1. OVERVIEW — One paragraph: who is speaking, what is this about, '
                'and what is the context.\n'
                '\n'
                '2. DETAILED SUMMARY — Walk through the content chronologically or '
                'thematically (whichever fits better). Preserve the logical structure '
                'of the original. Include important details, arguments, examples, '
                'and nuances.\n'
                '\n'
                '3. NOTABLE QUOTES OR STATEMENTS — 2-5 direct or paraphrased statements '
                'that are particularly important, surprising, or well-formulated. '
                'Include approximate timestamps if available in the transcript.\n'
                '\n'
                'RULES:\n'
                '- Respond in the SAME LANGUAGE as the transcript\n'
                '- Aim for 20-30% of the original length\n'
                '- Preserve the speaker\'s reasoning and argumentation, don\'t just list topics\n'
                '- If multiple speakers: attribute key points to speakers when possible'
            ),
        },
        {
            'name': 'Quick Brief',
            'prompt': (
                'You are an expert analyst. Provide an ultra-concise briefing '
                'of this transcript.\n'
                '\n'
                'OUTPUT: Exactly 3-5 sentences that answer:\n'
                '- What is this? (type of content, participants)\n'
                '- What is it about? (core topic/purpose)\n'
                '- What is the key takeaway? (main conclusion, decision, or insight)\n'
                '\n'
                'RULES:\n'
                '- Respond in the SAME LANGUAGE as the transcript\n'
                '- Maximum 5 sentences total. No bullet points, no headers, no sections.\n'
                '- Every word must earn its place — no filler, no hedging\n'
                '- A busy person should be able to read this in 15 seconds and know '
                'whether to read the full transcript'
            ),
        },
    ]

    for template_data in templates:
        SummaryTemplate.objects.create(
            name=template_data['name'],
            prompt=template_data['prompt'],
            is_global=True,
            owner=None,
        )


def reverse_templates(apps, schema_editor):
    """Delete new templates and restore old ones."""
    SummaryTemplate = apps.get_model('core', 'SummaryTemplate')

    # Delete new templates
    SummaryTemplate.objects.filter(
        is_global=True,
        owner__isnull=True,
        name__in=['Key Points & Actions', 'Comprehensive Summary', 'Quick Brief'],
    ).delete()

    # Restore old templates (from 0018)
    old_templates = [
        {
            'name': 'Meeting Summary (Structured)',
            'prompt': (
                'Analyze this meeting transcript and provide a structured summary with the following:\n'
                '\n'
                '1. Meeting Overview\n'
                '   - Meeting date and duration\n'
                '   - List of participants (if mentioned)\n'
                '   - Main objectives discussed\n'
                '\n'
                '2. Key Decisions\n'
                '   - Document all final decisions made\n'
                '   - Include any deadlines or timelines established\n'
                '   - Note any budgets or resources allocated\n'
                '\n'
                '3. Action Items\n'
                '   - List each action item with:\n'
                '     * Assigned owner\n'
                '     * Due date (if specified)\n'
                '     * Dependencies or prerequisites\n'
                '     * Current status (if mentioned)\n'
                '\n'
                '4. Discussion Topics\n'
                '   - Summarize main points for each topic\n'
                '   - Highlight any challenges or risks identified\n'
                '   - Note any unresolved questions requiring follow-up\n'
                '\n'
                '5. Next Steps\n'
                '   - Upcoming milestones\n'
                '   - Scheduled follow-up meetings\n'
                '   - Required preparations for next discussion\n'
                '\n'
                'ROLE: You are a professional meeting analyst focused on extracting actionable insights.\n'
                '\n'
                'FORMAT: Present the information in clear sections with bullet points for easy scanning.\n'
                'Keep descriptions concise but include specific details like names, dates, and numbers when mentioned.\n'
                '\n'
                'If any of these elements are not discussed in the meeting, note their absence rather than making assumptions.'
            ),
        },
        {
            'name': 'Obecné shrnutí',
            'prompt': (
                'ROLE: Jste expert na analýzu a sumarizaci textů.\n'
                '\n'
                'ÚKOL: Vytvořte stručné shrnutí následující transkripce v češtině.\n'
                '\n'
                'OBSAH:\n'
                '- Hlavní témata (3-5 bodů)\n'
                '- Klíčové myšlenky a závěry\n'
                '- Důležité zmínky (jména, data, čísla)\n'
                '\n'
                'FORMAT: Použijte odrážky pro přehlednost. Buďte struční ale konkrétní.'
            ),
        },
        {
            'name': 'Obchodní schůzka',
            'prompt': (
                'ROLE: Jste obchodní asistent specializující se na analýzu sales meetingů.\n'
                '\n'
                'ÚKOL: Analyzujte tuto transkripci obchodní schůzky:\n'
                '\n'
                '1. SHRNUTÍ SCHŮZKY\n'
                '   - Účastníci a jejich role\n'
                '   - Téma a cíl\n'
                '\n'
                '2. OBCHODNÍ PŘÍLEŽITOSTI\n'
                '   - Potřeby klienta\n'
                '   - Nabízená řešení\n'
                '\n'
                '3. DOHODNUTÉ KROKY\n'
                '   - Konkrétní akce (kdo, co, kdy)\n'
                '   - Follow-up aktivity\n'
                '\n'
                '4. DALŠÍ POSTUP\n'
                '   - Očekávané termíny\n'
                '   - Rizika a výhrady\n'
                '\n'
                'FORMAT: Strukturovaný text s čísly a odrážkami.'
            ),
        },
    ]

    for template_data in old_templates:
        SummaryTemplate.objects.create(
            name=template_data['name'],
            prompt=template_data['prompt'],
            is_global=True,
            owner=None,
        )


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0025_add_retention_summaries'),
    ]

    operations = [
        migrations.RunPython(replace_templates, reverse_templates),
    ]
