"""Central authorization for transcriptions (core/access.py)."""

import ast
from pathlib import Path

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import SimpleTestCase, TestCase

from core import access
from core.access import ACTIONS, Access, Role, get_access, get_transcription_or_404
from core.models import Transcription

CORE = Path(__file__).resolve().parent.parent


class GetAccessTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', 'owner@example.com', 'pw-owner-1')
        cls.other = User.objects.create_user('other', 'other@example.com', 'pw-other-1')
        cls.transcription = Transcription.objects.create(
            owner=cls.owner, status=Transcription.Status.COMPLETED, text='text')
        cls.note = Transcription.objects.create(
            owner=cls.owner, status=Transcription.Status.COMPLETED, text='note', is_ephemeral=True)

    def test_owner_may_do_everything(self):
        found = get_access(self.owner, self.transcription)
        self.assertEqual(found.role, Role.OWNER)
        for action in ACTIONS:
            self.assertTrue(found.allows(action), action)

    def test_other_user_has_no_access(self):
        found = get_access(self.other, self.transcription)
        self.assertEqual(found.role, Role.NONE)
        for action in ACTIONS:
            self.assertFalse(found.allows(action), action)

    def test_inactive_owner_and_anonymous_have_no_access(self):
        from django.contrib.auth.models import AnonymousUser
        inactive = User.objects.create_user('gone', 'gone@example.com', 'pw-gone-12', is_active=False)
        mine = Transcription.objects.create(owner=inactive, status='completed', text='x')
        self.assertEqual(get_access(inactive, mine).role, Role.NONE)
        self.assertEqual(get_access(AnonymousUser(), self.transcription).role, Role.NONE)
        self.assertEqual(get_access(None, self.transcription).role, Role.NONE)

    def test_ephemeral_note_is_not_reachable_from_the_web(self):
        self.assertEqual(get_access(self.owner, self.note).role, Role.NONE)
        with self.assertRaises(Http404):
            get_transcription_or_404(self.owner, self.note.pk, 'view')

    def test_lookup_returns_the_transcription_with_its_access(self):
        found = get_transcription_or_404(self.owner, self.transcription.pk, 'delete')
        self.assertEqual(found, self.transcription)
        self.assertEqual(found.access.role, Role.OWNER)

    def test_lookup_keeps_the_given_queryset(self):
        found = get_transcription_or_404(
            self.owner, self.transcription.pk, 'view',
            queryset=Transcription.objects.select_related('media_file'))
        self.assertIn('media_file', found._state.fields_cache)

    def test_lookup_hides_foreign_and_missing_transcriptions(self):
        import uuid
        for pk in (self.transcription.pk, uuid.uuid4()):
            with self.assertRaises(Http404):
                get_transcription_or_404(self.other, pk, 'view')

    def test_anonymous_and_unsaved_users_get_404_not_an_error(self):
        from django.contrib.auth.models import AnonymousUser
        ownerless = Transcription.objects.create(status='completed', text='x')
        for user in (AnonymousUser(), User(username='unsaved'), None):
            with self.subTest(user=user):
                self.assertEqual(get_access(user, ownerless).role, Role.NONE)
                for pk in (self.transcription.pk, ownerless.pk):
                    with self.assertRaises(Http404):
                        get_transcription_or_404(user, pk, 'view')

    def test_unknown_action_is_a_programming_error(self):
        with self.assertRaises(KeyError):
            get_transcription_or_404(self.owner, self.transcription.pk, 'no-such-action')

    def test_querysets(self):
        self.assertEqual(
            set(Transcription.objects.owned_by(self.owner)), {self.transcription, self.note})
        self.assertEqual(list(Transcription.objects.owned_by(self.other)), [])
        self.assertEqual(
            list(Transcription.objects.visible().accessible_to(self.owner)), [self.transcription])


class RoleRulesTest(SimpleTestCase):
    """Rules that sharing will rely on; no role below owner is handed out yet."""

    def access_for(self, role, **flags):
        return Access(role=role, **flags)

    def test_insufficient_role_is_forbidden_not_hidden(self):
        viewer = self.access_for(Role.VIEWER)
        self.assertTrue(viewer.allows('view'))
        self.assertFalse(viewer.allows('edit'))
        with self.assertRaises(PermissionDenied):
            access.require(viewer, 'edit')
        with self.assertRaises(Http404):
            access.require(self.access_for(Role.NONE), 'view')

    def test_editor_edits_but_does_not_own(self):
        editor = self.access_for(Role.EDITOR)
        for action in ('view', 'edit', 'flag', 'view_history', 'restore'):
            self.assertTrue(editor.allows(action), action)
        for action in ('manage_tags', 'generate_summary', 'delete_summary', 'delete',
                       'delete_media', 'cancel', 'retry', 'share'):
            self.assertFalse(editor.allows(action), action)

    def test_flags_narrow_what_a_role_may_see(self):
        bare = self.access_for(
            Role.EDITOR, include_summary=False, include_audio=False, allow_export=False)
        for action in ('view_summary', 'play_audio', 'export'):
            self.assertFalse(bare.allows(action), action)
        full = self.access_for(Role.VIEWER)
        for action in ('view_summary', 'play_audio', 'export'):
            self.assertTrue(full.allows(action), action)

    def test_only_the_owner_may_do_owner_actions(self):
        manager = self.access_for(Role.MANAGER)
        for action in ('manage_tags', 'generate_summary', 'delete', 'delete_media', 'cancel', 'retry'):
            self.assertFalse(manager.allows(action), action)


class NoAdHocOwnerFilterTest(SimpleTestCase):
    """Transcriptions are looked up through core/access.py or the queryset helpers.

    A call rooted at Transcription with an owner= keyword (other than create)
    is an ad hoc ownership filter: it would ignore sharing.
    """

    FILES = (
        ('views.py', 'automation_views.py', 'summary_service.py')
        + tuple(f'api_v1/{p.name}' for p in sorted((CORE / 'api_v1').glob('*.py')))
    )

    def offenders(self, source):
        found = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Attribute) and node.func.attr == 'create':
                continue
            # owner= / owner_id= / ...__owner= on the call itself or inside a Q() argument
            keywords = list(node.keywords)
            for arg in node.args:
                keywords += [k for call in ast.walk(arg) if isinstance(call, ast.Call)
                             for k in call.keywords]
            if not any(k.arg and (k.arg.endswith('owner') or k.arg.endswith('owner_id'))
                       for k in keywords):
                continue
            roots = [node.func] + node.args[:1]
            names = {n.id for root in roots for n in ast.walk(root) if isinstance(n, ast.Name)}
            if 'Transcription' in names:
                found.append(node.lineno)
        return found

    def test_detector_sees_the_old_pattern(self):
        old = ("t = get_object_or_404(Transcription.objects.visible(), pk=pk, owner=request.user)\n"
               "q = Transcription.objects.filter(owner=user)\n"
               "c = Transcription.objects.create(owner=user)\n"
               "i = Transcription.objects.filter(owner_id=user.pk)\n"
               "f = Transcription.objects.filter(Q(owner=user) | Q(pk=pk))\n")
        self.assertEqual(self.offenders(old), [1, 2, 4, 5])

    def test_no_ad_hoc_filter_in_the_web_layer(self):
        for name in self.FILES:
            with self.subTest(file=name):
                self.assertEqual(self.offenders((CORE / name).read_text()), [])


class SummaryRulesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from core.models import AIToolResult
        cls.owner = User.objects.create_user('owner', 'owner@example.com', 'pw-owner-1')
        cls.transcription = Transcription.objects.create(
            owner=cls.owner, status=Transcription.Status.COMPLETED, text='text')
        cls.flashcards = AIToolResult.objects.create(
            transcription=cls.transcription, tool_type=AIToolResult.ToolType.FLASHCARDS,
            result={'status': 'completed'}, llm_provider='ollama')

    def test_summary_delete_endpoint_deletes_summaries_only(self):
        from django.urls import reverse
        from core.models import AIToolResult
        self.client.login(username='owner', password='pw-owner-1')
        url = reverse('core:delete_summary', kwargs={
            'pk': self.transcription.pk, 'summary_id': self.flashcards.pk})
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertTrue(AIToolResult.objects.filter(pk=self.flashcards.pk).exists())
