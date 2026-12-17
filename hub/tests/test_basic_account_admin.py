from datetime import datetime

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from kobo.apps.kobo_auth.shortcuts import User


class BasicAccountCheckboxTestCase(TestCase):
    """
    The "Basic account" checkbox on the user change page of the Django admin.
    It is not a model field: it shows, and sets, whether the user lacks the
    `kpi.add_asset` permission
    """

    fixtures = ['test_data']

    def setUp(self):
        self.client.force_login(User.objects.get(username='adminuser'))
        self.user = User.objects.create_user(username='alice', password='alice')
        self.change_url = reverse('admin:kobo_auth_user_change', args=[self.user.pk])
        self.add_asset = Permission.objects.get(
            content_type__app_label='kpi', codename='add_asset'
        )

    def test_checkbox_is_on_the_change_page(self):
        response = self.client.get(self.change_url)

        assert response.status_code == 200
        assert response.context['adminform'].form['basic_account'].value() is False

    def test_checkbox_is_ticked_for_a_user_without_add_asset(self):
        self.user.user_permissions.remove(self.add_asset)

        response = self.client.get(self.change_url)

        assert response.context['adminform'].form['basic_account'].value() is True

    def test_checkbox_is_not_on_the_add_page(self):
        response = self.client.get(reverse('admin:kobo_auth_user_add'))

        assert response.status_code == 200
        assert b'basic_account' not in response.content

    def test_ticking_removes_only_add_asset(self):
        response = self._save_change_form({'basic_account': True})

        assert response.status_code == 302, self._get_form_errors(response)
        user = User.objects.get(pk=self.user.pk)
        assert not user.has_perm('kpi.add_asset')
        # The user can still work on projects shared with them
        assert user.has_perm('kpi.view_asset')
        assert user.has_perm('kpi.change_asset')

    def test_unticking_restores_add_asset(self):
        self.user.user_permissions.remove(self.add_asset)

        response = self._save_change_form({'basic_account': False})

        assert response.status_code == 302, self._get_form_errors(response)
        assert User.objects.get(pk=self.user.pk).has_perm('kpi.add_asset')

    def test_permissions_widget_still_works_when_checkbox_is_untouched(self):
        permission_ids = [
            pk
            for pk in self.user.user_permissions.values_list('pk', flat=True)
            if pk != self.add_asset.pk
        ]

        response = self._save_change_form({'user_permissions': permission_ids})

        assert response.status_code == 302, self._get_form_errors(response)
        assert not User.objects.get(pk=self.user.pk).has_perm('kpi.add_asset')

    def _get_form_errors(self, response):
        if not getattr(response, 'context', None):
            return ''
        errors = [response.context['adminform'].form.errors]
        for inline_formset in response.context['inline_admin_formsets']:
            errors.append(inline_formset.formset.errors)
            errors.append(inline_formset.formset.non_form_errors())
        return errors

    def _save_change_form(self, changes: dict):
        """
        Post the change form back as the page renders it, with `changes` applied
        """
        response = self.client.get(self.change_url)
        admin_form = response.context['adminform'].form
        data = {}
        for name, field in admin_form.fields.items():
            value = changes.get(name, admin_form.initial.get(name, field.initial))
            if value is None or field.disabled:
                continue
            if isinstance(value, bool):
                if value:
                    data[name] = 'on'
            elif isinstance(value, datetime):
                # `SplitDateTimeWidget`
                data[f'{name}_0'] = value.strftime('%Y-%m-%d')
                data[f'{name}_1'] = value.strftime('%H:%M:%S')
            elif isinstance(value, (list, tuple)):
                data[name] = [getattr(v, 'pk', v) for v in value]
            elif hasattr(value, 'all'):
                data[name] = [obj.pk for obj in value.all()]
            else:
                data[name] = getattr(value, 'pk', value)
        for inline_formset in response.context['inline_admin_formsets']:
            formset = inline_formset.formset
            for key, value in formset.management_form.initial.items():
                data[f'{formset.prefix}-{key}'] = value
            for form in formset.forms:
                for name, field in form.fields.items():
                    value = form.initial.get(name, field.initial)
                    if isinstance(value, bool):
                        if value:
                            data[form.add_prefix(name)] = 'on'
                    elif value is not None:
                        data[form.add_prefix(name)] = getattr(value, 'pk', value)
        return self.client.post(self.change_url, data)
