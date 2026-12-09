from django.core.management.base import BaseCommand
from core.tasks import cleanup_expired_files, cleanup_expired_notes


def _days(value):
    return 'never' if value is None else f'{value} days'


class Command(BaseCommand):
    help = 'Delete expired files and transcriptions based on retention settings'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        if dry_run:
            self.stdout.write(self.style.WARNING('Dry run - nothing is deleted'))

        report = {}
        result = cleanup_expired_files(dry_run=dry_run, report=report)
        for entry in report['users']:
            self.stdout.write(
                f"  {entry['username']}: {entry['files']} files "
                f"(retention {_days(entry['retention_files_days'])}), "
                f"{entry['transcriptions']} transcriptions "
                f"(retention {_days(entry['retention_transcriptions_days'])})"
            )
        self.stdout.write(self.style.SUCCESS(result))

        # In a real run the retention cleanup has already removed the notes it
        # selected; a dry run must not count them twice.
        exclude_ids = report['transcription_ids'] if dry_run else ()
        notes_result = cleanup_expired_notes(dry_run=dry_run, exclude_ids=exclude_ids)
        self.stdout.write(self.style.SUCCESS(notes_result))
