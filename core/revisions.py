"""Edits of a transcription: one locked write path, a history, no silent overwrites.

Every change of text, speakers or the title goes through a function here. It
locks the row, refuses the change when somebody else changed the same thing
since the caller loaded it (EditConflict), writes the change and records a
TranscriptionRevision holding the old and the new value.

Revisions hold transcript text: they are deleted with the transcription, are
not registered with auditlog and must never be copied into AuditEvent details.
"""
from contextlib import contextmanager

from django.db import transaction
from django.utils import timezone

from .models import Transcription, TranscriptionRevision

MAX_REVISIONS = 500

# Scope of a revision: what a later edit can collide with
SCOPE_ALL = '*'
SCOPE_TITLE = 'title'


class EditConflict(Exception):
    """The target changed after the caller loaded it.

    `revision` is the newer revision that collides, or None when it cannot be
    told any more (history pruned, unknown revision number).
    """

    def __init__(self, transcription, revision):
        super().__init__('edit conflict')
        self.transcription = transcription
        self.revision = revision

    @property
    def needs_reload(self):
        """The caller's view of the sentences is no longer valid: it has to reload."""
        return (self.revision is None or 'before' in self.revision.changes
                or self.revision.kind == TranscriptionRevision.Kind.SYSTEM)


class RestoreNotPossible(Exception):
    """The revision cannot be undone any more (the text was replaced since)."""


@contextmanager
def _locked(pk, authorize=None):
    """The transcription row, locked. `authorize(transcription)` runs under the
    lock and raises when the caller may no longer write (a share ended while
    the request was waiting for the lock)."""
    with transaction.atomic():
        transcription = Transcription.objects.select_for_update().get(pk=pk)
        if authorize is not None:
            authorize(transcription)
        yield transcription


def _overlap(a, b):
    if a == SCOPE_TITLE or b == SCOPE_TITLE:
        return a == b
    if a == SCOPE_ALL or b == SCOPE_ALL:
        return True
    return bool(set(a or ()) & set(b or ()))


def _check(transcription, expected_revision, scope):
    """Raise EditConflict when a revision newer than the caller's touches the scope."""
    if expected_revision is None or expected_revision == transcription.revision:
        return
    if expected_revision > transcription.revision:
        raise EditConflict(transcription, None)
    newer = list(transcription.revisions.filter(number__gt=expected_revision).order_by('-number'))
    if len(newer) != transcription.revision - expected_revision:
        # Part of the history since then is gone (pruned): nothing can be ruled out.
        raise EditConflict(transcription, None)
    for revision in newer:
        if _overlap(revision.changes.get('scope'), scope):
            raise EditConflict(transcription, revision)


def author_label(user):
    if user is None:
        return ''
    return user.get_full_name() or user.username


def _record(transcription, user, kind, changes, fields, restored_from=None):
    transcription.recorded = True  # tells the caller that this call wrote a revision
    transcription.revision += 1
    transcription.last_edited_by = user
    transcription.last_edited_at = timezone.now()
    transcription.save(update_fields=list(fields) + ['revision', 'last_edited_by', 'last_edited_at'])
    TranscriptionRevision.objects.create(
        transcription=transcription, number=transcription.revision, author=user,
        author_name=author_label(user), kind=kind, changes=changes, restored_from=restored_from,
    )
    transcription.revisions.filter(number__lte=transcription.revision - MAX_REVISIONS).delete()


def _join_text(segments):
    return ' '.join(s.get('text', '') for s in segments)


def _write_segments(transcription, items):
    """Fields to save after the items were applied. The full text is rebuilt only
    when a sentence text changed (a speaker change must not touch it)."""
    if any(item['field'] == 'text' for item in items):
        transcription.text = _join_text(transcription.segments)
        return ['segments', 'text']
    return ['segments']


def _content(segments):
    """Segments without what is not versioned (flags)."""
    return [{k: v for k, v in s.items() if k != 'flagged'} for s in (segments or [])]


def edit_segment(pk, user, index, *, text=None, speaker=None, expected_revision=None, authorize=None):
    """Change the text and / or the speaker of one segment. IndexError for a bad index."""
    with _locked(pk, authorize) as transcription:
        segments = transcription.segments or []
        # Conflict first: after a whole-text replacement the index may not exist any more.
        _check(transcription, expected_revision, [index])
        if not 0 <= index < len(segments):
            raise IndexError(index)

        segment = segments[index]
        items = []
        if text is not None and text.strip() != segment.get('text'):
            items.append({'index': index, 'field': 'text', 'old': segment.get('text'), 'new': text.strip()})
        if speaker is not None:
            new_speaker = speaker.strip() or None
            if new_speaker != segment.get('speaker'):
                items.append({'index': index, 'field': 'speaker',
                              'old': segment.get('speaker'), 'new': new_speaker})
        if not items:
            return transcription

        for item in items:
            segment[item['field']] = item['new']
        _record(transcription, user, TranscriptionRevision.Kind.SEGMENT,
                {'scope': [index], 'items': items}, _write_segments(transcription, items))
        return transcription


def set_title(pk, user, title, *, expected_revision=None, authorize=None):
    with _locked(pk, authorize) as transcription:
        _check(transcription, expected_revision, SCOPE_TITLE)
        title = title.strip()
        if title == transcription.title:
            return transcription
        changes = {'scope': SCOPE_TITLE, 'title': {'old': transcription.title, 'new': title}}
        transcription.title = title
        _record(transcription, user, TranscriptionRevision.Kind.TITLE, changes, ['title'])
        return transcription


def rename_speaker(pk, user, old_name, new_name, *, expected_revision=None, authorize=None):
    """Rename a speaker in every segment. Returns (transcription, number of segments)."""
    with _locked(pk, authorize) as transcription:
        _check(transcription, expected_revision, SCOPE_ALL)
        segments = transcription.segments or []
        items = [
            {'index': i, 'field': 'speaker', 'old': old_name, 'new': new_name}
            for i, segment in enumerate(segments) if segment.get('speaker') == old_name
        ]
        if not items:
            return transcription, 0
        for item in items:
            segments[item['index']]['speaker'] = new_name
        _record(transcription, user, TranscriptionRevision.Kind.RENAME_SPEAKER,
                {'scope': SCOPE_ALL, 'items': items}, ['segments'])
        return transcription, len(items)


def replace_text(pk, user, new_text, *, expected_revision=None, authorize=None):
    """Replace the whole text: the segments collapse into one covering the duration."""
    with _locked(pk, authorize) as transcription:
        _check(transcription, expected_revision, SCOPE_ALL)
        new_text = new_text.strip()
        if not new_text:
            return transcription
        segments = transcription.segments or []
        if new_text == transcription.text and len(segments) == 1 and segments[0].get('text') == new_text:
            return transcription
        changes = {
            'scope': SCOPE_ALL,
            'before': {'segments': transcription.segments, 'text': transcription.text},
            'after_text': new_text,
        }
        duration = transcription.display_duration or 0
        transcription.text = new_text
        transcription.segments = [{'start': 0.0, 'end': float(duration), 'text': new_text}]
        _record(transcription, user, TranscriptionRevision.Kind.FULL_TEXT, changes, ['segments', 'text'])
        return transcription


def toggle_flag(pk, index, *, authorize=None):
    """Flip the flag of a segment under the lock. Flags are not versioned."""
    with _locked(pk, authorize) as transcription:
        segments = transcription.segments or []
        if not 0 <= index < len(segments):
            raise IndexError(index)
        segments[index]['flagged'] = not segments[index].get('flagged', False)
        transcription.save(update_fields=['segments'])
        return transcription


def restore(pk, user, number, *, authorize=None):
    """Undo one revision by writing its old values back as a new revision."""
    with _locked(pk, authorize) as transcription:
        revision = transcription.revisions.get(number=number)  # DoesNotExist: caller answers 404
        changes = revision.changes
        kind = TranscriptionRevision.Kind.RESTORE

        if 'title' in changes:
            old = changes['title']['old']
            if old == transcription.title:
                return transcription
            new_changes = {'scope': SCOPE_TITLE, 'title': {'old': transcription.title, 'new': old}}
            transcription.title = old
            _record(transcription, user, kind, new_changes, ['title'], restored_from=number)
            return transcription

        if 'before' in changes:
            before = changes['before']
            if (_content(before['segments']) == _content(transcription.segments)
                    and before['text'] == transcription.text):
                return transcription
            new_changes = {
                'scope': SCOPE_ALL,
                'before': {'segments': transcription.segments, 'text': transcription.text},
            }
            transcription.segments = changes['before']['segments']
            transcription.text = changes['before']['text']
            _record(transcription, user, kind, new_changes, ['segments', 'text'], restored_from=number)
            return transcription

        # Segment indexes are only valid while the segments were not replaced.
        later = transcription.revisions.filter(number__gt=number)
        if any('before' in r.changes for r in later):
            raise RestoreNotPossible
        segments = transcription.segments or []
        items = []
        for item in changes.get('items', []):
            index, field = item['index'], item['field']
            if not 0 <= index < len(segments) or segments[index].get(field) == item['old']:
                continue
            items.append({'index': index, 'field': field,
                          'old': segments[index].get(field), 'new': item['old']})
            segments[index][field] = item['old']
        if not items:
            return transcription
        scope = SCOPE_ALL if changes.get('scope') == SCOPE_ALL else sorted({i['index'] for i in items})
        _record(transcription, user, kind, {'scope': scope, 'items': items},
                _write_segments(transcription, items), restored_from=number)
        return transcription


def record_system_rewrite(transcription, before_segments, before_text):
    """A background job rebuilt the sentences. Call under the row lock, after saving.

    Recorded so that pages opened before it get a conflict instead of writing
    into the wrong sentence. When people had edited the transcription, the
    previous state is kept and can be restored.
    """
    if (_content(before_segments) == _content(transcription.segments)
            and before_text == transcription.text):
        return
    changes = {'scope': SCOPE_ALL}
    if transcription.revision:
        changes['before'] = {'segments': before_segments, 'text': before_text}
    transcription.revision += 1
    transcription.save(update_fields=['revision'])
    TranscriptionRevision.objects.create(
        transcription=transcription, number=transcription.revision, author=None, author_name='',
        kind=TranscriptionRevision.Kind.SYSTEM, changes=changes)
    transcription.revisions.filter(number__lte=transcription.revision - MAX_REVISIONS).delete()
