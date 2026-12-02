import base64
from io import BytesIO

import openpyxl
from django.contrib.auth.models import Permission
from django.core.management import call_command
from rest_framework import status
from rest_framework.reverse import reverse

from kobo.apps.kobo_auth.shortcuts import User
from kpi.constants import (
    ASSET_TYPE_COLLECTION,
    ASSET_TYPE_SURVEY,
    PERM_ADD_ASSET,
    PERM_CHANGE_ASSET,
    PERM_MANAGE_ASSET,
    PERM_VIEW_ASSET,
)
from kpi.models import Asset, ImportTask
from kpi.models.import_export_task import ImportExportStatusChoices
from kpi.tests.base_test_case import BaseTestCase
from kpi.utils.permissions import (
    grant_default_model_level_perms,
    is_basic_account,
    user_can_create_assets,
)
from kpi.utils.strings import to_str


class BasicAccountTestCase(BaseTestCase):
    """
    A "Basic account" (`ExtraUserDetail.basic_account`) cannot create new
    assets (projects or library items) but keeps full use of what is shared
    with it.
    """

    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password='owner')
        self.basic = User.objects.create_user(username='basic', password='basic')
        self.shared_asset = Asset.objects.create(
            owner=self.owner,
            asset_type=ASSET_TYPE_SURVEY,
            name='Shared project',
            content={'survey': [{'type': 'text', 'name': 'q1', 'label': ['Q1']}]},
        )
        self.shared_asset.assign_perm(self.basic, PERM_MANAGE_ASSET)
        self._set_basic_account(self.basic, True)
        self.client.login(username='basic', password='basic')

    def test_new_user_is_not_basic_and_can_create(self):
        user = User.objects.create_user(username='newcomer', password='newcomer')

        assert not is_basic_account(user)
        assert user.has_perm(f'kpi.{PERM_ADD_ASSET}')
        assert user_can_create_assets(user)

    def test_ticking_the_flag_revokes_add_asset(self):
        basic = User.objects.get(pk=self.basic.pk)

        assert is_basic_account(basic)
        assert not basic.has_perm(f'kpi.{PERM_ADD_ASSET}')
        # Only `add_asset` goes: the other model-level gates stay
        assert basic.has_perm(f'kpi.{PERM_VIEW_ASSET}')
        assert basic.has_perm(f'kpi.{PERM_CHANGE_ASSET}')
        assert not user_can_create_assets(basic)

    def test_unticking_the_flag_restores_add_asset(self):
        self._set_basic_account(self.basic, False)
        basic = User.objects.get(pk=self.basic.pk)

        assert not is_basic_account(basic)
        assert basic.has_perm(f'kpi.{PERM_ADD_ASSET}')
        assert user_can_create_assets(basic)

    def test_flag_wins_over_a_manually_granted_add_asset(self):
        self.basic.user_permissions.add(
            Permission.objects.get(content_type__app_label='kpi', codename='add_asset')
        )
        basic = User.objects.get(pk=self.basic.pk)

        assert basic.has_perm(f'kpi.{PERM_ADD_ASSET}')
        assert not user_can_create_assets(basic)
        response = self.client.post(
            reverse(self._get_endpoint('asset-list')),
            data={'asset_type': ASSET_TYPE_SURVEY, 'name': 'Sneaky'},
            format='json',
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_default_perms_are_not_granted_back(self):
        grant_default_model_level_perms(self.basic)
        call_command('grant_default_permissions')
        basic = User.objects.get(pk=self.basic.pk)

        assert not basic.has_perm(f'kpi.{PERM_ADD_ASSET}')

    def test_basic_account_cannot_create_project(self):
        assets_before = Asset.objects.count()

        response = self.client.post(
            reverse(self._get_endpoint('asset-list')),
            data={'asset_type': ASSET_TYPE_SURVEY, 'name': 'New project'},
            format='json',
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert 'cannot create new projects' in response.data['detail']
        assert Asset.objects.count() == assets_before

    def test_basic_account_cannot_create_library_item(self):
        response = self.client.post(
            reverse(self._get_endpoint('asset-list')),
            data={'asset_type': ASSET_TYPE_COLLECTION, 'name': 'New collection'},
            format='json',
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_basic_account_cannot_clone_a_project_it_manages(self):
        response = self.client.post(
            reverse(self._get_endpoint('asset-list')),
            data={
                'clone_from': self.shared_asset.uid,
                'name': 'Clone',
                'asset_type': ASSET_TYPE_SURVEY,
            },
            format='json',
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_basic_account_cannot_import_xlsform_as_new_project(self):
        assets_before = Asset.objects.count()

        response = self.client.post(
            reverse(self._get_endpoint('importtask-list')),
            self._xlsform_task_data('Imported'),
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not ImportTask.objects.filter(user=self.basic).exists()
        assert Asset.objects.count() == assets_before

    def test_basic_account_cannot_import_into_a_collection(self):
        collection = Asset.objects.create(
            owner=self.owner, asset_type=ASSET_TYPE_COLLECTION, name='Collection'
        )
        collection.assign_perm(self.basic, PERM_CHANGE_ASSET)
        task_data = self._xlsform_task_data('Into collection')
        task_data['destination'] = self._asset_url(collection)

        response = self.client.post(
            reverse(self._get_endpoint('importtask-list')), task_data
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_basic_account_can_replace_form_of_shared_project(self):
        task_data = self._xlsform_task_data('Replaced')
        task_data['destination'] = self._asset_url(self.shared_asset)

        response = self.client.post(
            reverse(self._get_endpoint('importtask-list')), task_data
        )

        assert response.status_code == status.HTTP_201_CREATED
        task = ImportTask.objects.get(uid=response.data['uid'])
        assert task.status == ImportExportStatusChoices.COMPLETE
        self.shared_asset.refresh_from_db()
        names = [row.get('name') for row in self.shared_asset.content['survey']]
        assert 'replaced_q' in names

    def test_queued_import_fails_if_user_became_basic(self):
        self._set_basic_account(self.basic, False)
        task = ImportTask.objects.create(
            user=self.basic, data=self._xlsform_task_data('Queued', for_task=True)
        )
        self._set_basic_account(self.basic, True)
        assets_before = Asset.objects.count()

        task.run()

        task.refresh_from_db()
        assert task.status == ImportExportStatusChoices.ERROR
        assert task.messages['error_type'] == 'PermissionDenied'
        assert Asset.objects.count() == assets_before

    def test_basic_account_keeps_full_use_of_a_managed_project(self):
        detail_url = self._asset_url(self.shared_asset)

        response = self.client.get(detail_url)
        assert response.status_code == status.HTTP_200_OK

        response = self.client.patch(
            detail_url, data={'name': 'Renamed by basic'}, format='json'
        )
        assert response.status_code == status.HTTP_200_OK
        self.shared_asset.refresh_from_db()
        assert self.shared_asset.name == 'Renamed by basic'

        # Sharing is a "Manage project" action
        colleague = User.objects.create_user(username='colleague', password='x')
        response = self.client.post(
            reverse(
                self._get_endpoint('asset-permission-assignment-list'),
                kwargs={'uid_asset': self.shared_asset.uid},
            ),
            data={
                'user': self.obj_to_url(colleague),
                'permission': self.obj_to_url(
                    Permission.objects.get(codename=PERM_VIEW_ASSET)
                ),
            },
            format='json',
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert self.shared_asset.has_perm(colleague, PERM_VIEW_ASSET)

    def test_me_exposes_can_create_assets(self):
        response = self.client.get(reverse('currentuser-detail'))
        assert response.status_code == status.HTTP_200_OK
        assert response.data['can_create_assets'] is False

        self.client.login(username='owner', password='owner')
        response = self.client.get(reverse('currentuser-detail'))
        assert response.data['can_create_assets'] is True

    def _asset_url(self, asset):
        return reverse(
            self._get_endpoint('asset-detail'), kwargs={'uid_asset': asset.uid}
        )

    @staticmethod
    def _set_basic_account(user, value):
        extra_details = User.objects.get(pk=user.pk).extra_details
        extra_details.basic_account = value
        extra_details.save()

    @staticmethod
    def _xlsform_task_data(name, for_task=False):
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.title = 'survey'
        worksheet.append(['type', 'name', 'label'])
        worksheet.append(['text', 'replaced_q', 'Replaced question'])
        stream = BytesIO()
        workbook.save(stream)
        encoded = to_str(base64.b64encode(stream.getvalue()))
        if for_task:
            # Shape that `ImportTaskViewSet.create()` stores in `ImportTask.data`
            return {
                'base64Encoded': encoded,
                'filename': name,
                'library': False,
            }
        return {'base64Encoded': f'base64:{encoded}', 'name': name}
