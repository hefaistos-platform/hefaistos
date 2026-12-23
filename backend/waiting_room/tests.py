from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, SimpleTestCase
from graphql import GraphQLError

from identity.decorators import Roles
from organizations.models import MISPInstance, Organization
from waiting_room.models import WaitingCase
from waiting_room.schema import (
    CreateWaitingCase,
    DeleteWaitingCase,
    ImportWaitingCasesFromMISP,
    PromoteWaitingCaseToWorkbench,
)


class WaitingRoomPermissionTests(SimpleTestCase):
    def _info(self, role):
        user = SimpleNamespace(
            is_anonymous=False,
            role=role,
            is_superuser=False,
            is_staff=False,
            organization=SimpleNamespace(id='org-1'),
            id='u-1',
        )
        return SimpleNamespace(context=SimpleNamespace(user=user))

    def test_create_requires_reviewer_or_admin(self):
        with self.assertRaises(Exception):
            CreateWaitingCase.mutate(
                None,
                self._info(Roles.ANALYST),
                input=SimpleNamespace(title='X', short_description='Y'),
                auto_enrich=False,
            )

    def test_promote_requires_analyst(self):
        with self.assertRaises(Exception):
            PromoteWaitingCaseToWorkbench.mutate(
                None,
                self._info(Roles.REVIEWER),
                id='00000000-0000-0000-0000-000000000001',
                title='Test',
            )


class WaitingRoomBusinessTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.org = Organization.objects.create(name='Waiting Org')
        self.reviewer = user_model.objects.create_user(
            username='reviewer',
            password='pw',
            organization=self.org,
            role=Roles.REVIEWER,
        )
        self.analyst = user_model.objects.create_user(
            username='analyst',
            password='pw',
            organization=self.org,
            role=Roles.ANALYST,
        )
        self.admin = user_model.objects.create_user(
            username='admin',
            password='pw',
            organization=self.org,
            role=Roles.ADMIN,
        )
        self.other_reviewer = user_model.objects.create_user(
            username='reviewer2',
            password='pw',
            organization=self.org,
            role=Roles.REVIEWER,
        )
        self.misp = MISPInstance.objects.create(
            organization=self.org,
            name='Main MISP',
            url='https://misp.example',
            auth_key='secret',
            verify_ssl=False,
        )

    def _info(self, user):
        return SimpleNamespace(context=SimpleNamespace(user=user))

    def test_required_fields_validation(self):
        with self.assertRaises(GraphQLError):
            CreateWaitingCase.mutate(
                None,
                self._info(self.reviewer),
                input=SimpleNamespace(title='   ', short_description='ok'),
                auto_enrich=False,
            )

        with self.assertRaises(GraphQLError):
            CreateWaitingCase.mutate(
                None,
                self._info(self.reviewer),
                input=SimpleNamespace(title='ok', short_description=' '),
                auto_enrich=False,
            )

    @patch('waiting_room.misp.fetch_misp_events')
    def test_misp_import_dedupes_by_instance_and_event(self, mock_fetch):
        mock_fetch.return_value = [
            {'id': '1001', 'info': 'Event A', 'Attribute': []},
            {'id': '1001', 'info': 'Event A Duplicate', 'Attribute': []},
        ]

        result = ImportWaitingCasesFromMISP.mutate(
            None,
            self._info(self.reviewer),
            misp_instance_id=self.misp.id,
            event_id=None,
            tag=None,
            limit=25,
            run_ai_enrichment=False,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.imported_count, 1)
        self.assertEqual(result.skipped_count, 1)
        self.assertEqual(
            WaitingCase.objects.filter(misp_instance=self.misp, misp_event_id='1001').count(),
            1,
        )

    @patch('waiting_room.misp.fetch_misp_events')
    def test_misp_import_filters_by_required_tag(self, mock_fetch):
        mock_fetch.return_value = [
            {'id': '2001', 'info': 'Tagged Event', 'Attribute': [], 'Tag': [{'name': 'HEFAISTOS'}]},
            {'id': '2002', 'info': 'Not Tagged Event', 'Attribute': [], 'Tag': [{'name': 'OTHER'}]},
        ]

        result = ImportWaitingCasesFromMISP.mutate(
            None,
            self._info(self.reviewer),
            misp_instance_id=self.misp.id,
            event_id=None,
            tag='HEFAISTOS',
            limit=25,
            run_ai_enrichment=False,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.imported_count, 1)
        self.assertEqual(result.skipped_count, 1)
        self.assertTrue(WaitingCase.objects.filter(misp_instance=self.misp, misp_event_id='2001').exists())
        self.assertFalse(WaitingCase.objects.filter(misp_instance=self.misp, misp_event_id='2002').exists())

    @patch('waiting_room.misp.requests.post')
    def test_misp_import_pages_past_ledgered_events(self, mock_post):
        def rest_search(*args, **kwargs):
            body = kwargs['json']
            self.assertEqual(body['order'], 'timestamp desc')
            first = (body['page'] - 1) * body['limit']
            event_ids = range(first + 1, min(first + body['limit'], 30) + 1)
            response = SimpleNamespace(raise_for_status=lambda: None)
            response.json = lambda: {'response': [
                {'Event': {'id': str(i), 'info': f'Event {i}', 'Tag': [{'name': 'HEFAISTOS'}]}}
                for i in event_ids
            ]}
            return response

        mock_post.side_effect = rest_search
        for expected in (25, 5, 0):
            result = ImportWaitingCasesFromMISP.mutate(
                None, self._info(self.reviewer), misp_instance_id=self.misp.id,
                tag='HEFAISTOS', limit=25, run_ai_enrichment=False,
            )
            self.assertTrue(result.success)
            self.assertEqual(result.imported_count, expected)
        self.assertEqual(WaitingCase.objects.filter(misp_instance=self.misp).count(), 30)
        self.assertTrue(any(call.kwargs['json']['page'] == 2 for call in mock_post.call_args_list))

    @patch('waiting_room.misp.fetch_misp_events')
    def test_misp_import_continues_after_full_page_of_wrong_tags(self, mock_fetch):
        mock_fetch.side_effect = [
            [{'id': '1', 'Tag': [{'name': 'OTHER'}]}, {'id': '2', 'Tag': [{'name': 'OTHER'}]}],
            [{'id': '3', 'Tag': [{'name': 'HEFAISTOS'}]}],
        ]
        result = ImportWaitingCasesFromMISP.mutate(
            None, self._info(self.reviewer), misp_instance_id=self.misp.id,
            tag='HEFAISTOS', limit=2, run_ai_enrichment=False,
        )
        self.assertEqual(result.imported_count, 1)
        self.assertEqual(result.skipped_count, 2)
        self.assertEqual(mock_fetch.call_args.kwargs['page'], 2)

    @patch('waiting_room.misp.fetch_misp_events')
    def test_misp_repeated_page_reports_error_instead_of_looping(self, mock_fetch):
        mock_fetch.return_value = [{'id': '1', 'Tag': [{'name': 'OTHER'}]}]
        with self.assertRaisesMessage(GraphQLError, 'MISP repeated a page'):
            ImportWaitingCasesFromMISP.mutate(
                None, self._info(self.reviewer), misp_instance_id=self.misp.id,
                tag='HEFAISTOS', limit=1, run_ai_enrichment=False,
            )
        self.assertEqual(mock_fetch.call_count, 2)

    def test_promote_creates_workbench_and_marks_case_promoted(self):
        waiting_case = WaitingCase.objects.create(
            organization=self.org,
            created_by=self.reviewer,
            title='Suspicious PowerShell',
            short_description='Detect suspicious powershell with encoded command',
            detection_objective='Track suspicious process chain and script artifacts.',
            mapped_ttps=['T1059.001'],
            status=WaitingCase.LifecycleStatus.READY,
        )

        result = PromoteWaitingCaseToWorkbench.mutate(
            None,
            self._info(self.analyst),
            id=waiting_case.id,
            title='Promoted PowerShell Case',
        )

        self.assertTrue(result.success)
        waiting_case.refresh_from_db()
        self.assertEqual(waiting_case.status, WaitingCase.LifecycleStatus.PROMOTED)
        self.assertIsNotNone(waiting_case.promoted_graph_id)
        self.assertEqual(waiting_case.promoted_graph.goal, waiting_case.short_description)
        self.assertEqual(waiting_case.promoted_graph.technical_context, waiting_case.detection_objective)
        self.assertRegex(waiting_case.promoted_graph.custom_id or '', r'^DE\d{6}$')
        self.assertEqual(
            waiting_case.promoted_graph.title,
            f"[{waiting_case.promoted_graph.custom_id}]Promoted PowerShell Case",
        )

    def test_promote_normalizes_overridden_de_prefix_in_title(self):
        waiting_case = WaitingCase.objects.create(
            organization=self.org,
            created_by=self.reviewer,
            title='Suspicious PowerShell',
            short_description='Detect suspicious powershell with encoded command',
            status=WaitingCase.LifecycleStatus.READY,
        )

        result = PromoteWaitingCaseToWorkbench.mutate(
            None,
            self._info(self.analyst),
            id=waiting_case.id,
            title='[DE999999]Promoted PowerShell Case',
        )

        self.assertTrue(result.success)
        waiting_case.refresh_from_db()
        self.assertEqual(
            waiting_case.promoted_graph.title,
            f"[{waiting_case.promoted_graph.custom_id}]Promoted PowerShell Case",
        )

    def test_delete_waiting_case_allowed_for_author(self):
        waiting_case = WaitingCase.objects.create(
            organization=self.org,
            created_by=self.reviewer,
            title='Delete Me',
            short_description='desc',
            status=WaitingCase.LifecycleStatus.NEW,
        )

        result = DeleteWaitingCase.mutate(None, self._info(self.reviewer), id=waiting_case.id)
        self.assertTrue(result.success)
        self.assertFalse(WaitingCase.objects.filter(id=waiting_case.id).exists())

    def test_delete_waiting_case_allowed_for_admin(self):
        waiting_case = WaitingCase.objects.create(
            organization=self.org,
            created_by=self.reviewer,
            title='Delete Me Admin',
            short_description='desc',
            status=WaitingCase.LifecycleStatus.NEW,
        )

        result = DeleteWaitingCase.mutate(None, self._info(self.admin), id=waiting_case.id)
        self.assertTrue(result.success)
        self.assertFalse(WaitingCase.objects.filter(id=waiting_case.id).exists())

    def test_delete_waiting_case_denied_for_non_author_non_admin(self):
        waiting_case = WaitingCase.objects.create(
            organization=self.org,
            created_by=self.reviewer,
            title='Cannot Delete',
            short_description='desc',
            status=WaitingCase.LifecycleStatus.NEW,
        )

        with self.assertRaises(GraphQLError):
            DeleteWaitingCase.mutate(None, self._info(self.other_reviewer), id=waiting_case.id)
