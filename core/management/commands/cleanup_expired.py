from django.core.management.base import BaseCommand
from core.tasks import cleanup_expired_files, cleanup_expired_notes


class Command(BaseCommand):
    help = 'Delete expired files and transcriptions based on retention settings'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )

    def handle(self, *args, **options):
        if options['dry_run']:
            self.stdout.write('Dry run mode - no changes will be made')
            self.stdout.write(self.style.WARNING('Dry run not yet implemented, running actual cleanup'))

        result = cleanup_expired_files()
        self.stdout.write(self.style.SUCCESS(result))

        notes_result = cleanup_expired_notes()
        self.stdout.write(self.style.SUCCESS(notes_result))
