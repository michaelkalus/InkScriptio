"""
Management command to safely delete test data before sharing the app with real users.

Deletes:
  - All MediaFile objects (+ files from disk)
  - All Transcription objects
  - All AIToolResult objects
  - All Tag objects
  - All TranscriptionLog objects (statistics)
  - All SummaryLog objects (statistics)
  - All AuditEvent objects

Optionally keeps superuser accounts (--keep-superusers).
Non-superuser users are NOT deleted by default.

Usage:
  python manage.py reset_test_data --dry-run
  python manage.py reset_test_data --confirm
"""

import os
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = 'Delete all test data to start fresh with real users (use --dry-run first)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without making any changes',
        )
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Actually perform the deletion (required unless --dry-run)',
        )
        parser.add_argument(
            '--keep-users',
            action='store_true',
            default=True,
            help='Keep all user accounts (default: True)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        confirm = options['confirm']

        if not dry_run and not confirm:
            raise CommandError(
                'You must specify either --dry-run (preview) or --confirm (execute).\n'
                'Run with --dry-run first to see what will be deleted.'
            )

        # Import models here to avoid issues during startup
        from core.models import MediaFile, Transcription, AIToolResult, Tag, TranscriptionLog, SummaryLog
        from accounts.models import AuditEvent

        # Count everything
        media_files = MediaFile.objects.all()
        transcriptions = Transcription.objects.all()
        ai_results = AIToolResult.objects.all()
        tags = Tag.objects.all()
        transcription_logs = TranscriptionLog.objects.all()
        summary_logs = SummaryLog.objects.all()
        audit_events = AuditEvent.objects.all()

        self.stdout.write('\n=== Test Data Reset Preview ===\n')
        self.stdout.write(f'  MediaFile records:       {media_files.count():>6}')
        self.stdout.write(f'  Transcription records:   {transcriptions.count():>6}')
        self.stdout.write(f'  AIToolResult records:    {ai_results.count():>6}')
        self.stdout.write(f'  Tag records:             {tags.count():>6}')
        self.stdout.write(f'  TranscriptionLog entries:{transcription_logs.count():>6}  (usage statistics)')
        self.stdout.write(f'  SummaryLog entries:      {summary_logs.count():>6}  (usage statistics)')
        self.stdout.write(f'  AuditEvent entries:      {audit_events.count():>6}')
        self.stdout.write('')

        # Collect file paths before deletion
        file_paths = list(
            media_files.exclude(file='').values_list('file', flat=True)
        )
        self.stdout.write(f'  Files on disk to delete: {len(file_paths):>6}')
        self.stdout.write('')

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN — no changes made.'))
            self.stdout.write('Run with --confirm to actually delete this data.')
            return

        # Double confirmation via input
        self.stdout.write(self.style.ERROR('WARNING: This will permanently delete all data listed above!'))
        answer = input('Type "yes" to confirm: ')
        if answer.strip().lower() != 'yes':
            self.stdout.write('Aborted.')
            return

        with transaction.atomic():
            # Delete in safe order (FK constraints)
            ai_results.delete()
            self.stdout.write('  Deleted AIToolResult records.')

            summary_logs.delete()
            self.stdout.write('  Deleted SummaryLog entries.')

            transcription_logs.delete()
            self.stdout.write('  Deleted TranscriptionLog entries.')

            audit_events.delete()
            self.stdout.write('  Deleted AuditEvent entries.')

            transcriptions.delete()
            self.stdout.write('  Deleted Transcription records.')

            tags.delete()
            self.stdout.write('  Deleted Tag records.')

            media_files.delete()
            self.stdout.write('  Deleted MediaFile records.')

        # Delete actual files from disk (outside transaction — non-reversible)
        deleted_files = 0
        missing_files = 0
        from django.conf import settings
        media_root = settings.MEDIA_ROOT

        for rel_path in file_paths:
            if not rel_path:
                continue
            abs_path = os.path.join(media_root, rel_path)
            if os.path.exists(abs_path):
                try:
                    os.remove(abs_path)
                    deleted_files += 1
                except OSError as e:
                    self.stderr.write(f'  Could not delete {abs_path}: {e}')
            else:
                missing_files += 1

        self.stdout.write(f'  Deleted {deleted_files} files from disk ({missing_files} already missing).')
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS('Done. All test data has been removed.'))
        self.stdout.write('User accounts were kept. Usage statistics are now reset.')
