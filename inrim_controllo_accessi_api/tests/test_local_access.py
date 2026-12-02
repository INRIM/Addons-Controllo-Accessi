from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.addons.inrim_controllo_accessi_api.tests.common import TestCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install", "inrim")
class TestLocalAccessApi(TestCommon):
    URL = '/api/punto_accesso/add_local_access'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.now = fields.Datetime.now()
        cls.persona = cls.env.ref('inrim_anagrafiche.inrim_demo_ca_persona_6')
        tags = cls.env['ca.tag'].create([
            {'name': f'LAB-TEST-{n}', 'tag_code': f'E0000000000LAB0{n}'}
            for n in (1, 2)
        ])
        cls.tag_persona, cls.tag_persona_2 = [
            cls.env['ca.tag_persona'].create({
                'ca_persona_id': cls.persona.id,
                'ca_tag_id': tag.id,
                'date_start': cls.now - timedelta(days=1),
                'date_end': cls.now + relativedelta(days=30),
            }) for tag in tags
        ]
        lettore = cls.env.ref(
            'inrim_anagrafiche.inrim_demo_ca_lettore_3').copy({
                'name': 'Lettore lab test', 'reader_ip': '192.0.2.77'})
        cls.lab = cls.env['ca.punto_accesso'].create({
            'ca_spazio_id': cls.env.ref(
                'inrim_anagrafiche.ca_spazio_1p002').id,
            'ca_lettore_id': lettore.id,
            'typology': 'local_access',
            'enable_sync': False,
            'allowed_users': [(6, 0, [
                cls.env.ref('inrim_anagrafiche.inrim_demo_user_3').id])],
            'date_start': fields.Date.today(),
            'date_end': fields.Date.today() + relativedelta(days=60),
        })

    def _body(self, **extra):
        body = {
            'ca_punto_accesso_id.id': self.lab.id,
            'ca_persona_id.id': self.persona.id,
            'ca_tag_persona_id.id': self.tag_persona.id,
            'date_start': fields.Datetime.to_string(self.now),
            'date_end': fields.Datetime.to_string(
                self.now + timedelta(days=10)),
        }
        body.update(extra)
        return {k: v for k, v in body.items() if v is not None}

    def _post(self, token=None, **extra):
        return self.opener.post(
            self.api_url + self.URL, json=self._body(**extra),
            headers={'token': token or self.token})

    def _links(self):
        self.env.invalidate_all()
        return self.env['ca.tag_lettore'].search([
            ('ca_punto_accesso_id', '=', self.lab.id)])

    def assertRefused(self, response, text):
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn(text, response.json()['error'])

    def test_enable_like_wizard(self):
        response = self._post()
        self.assertEqual(response.status_code, 200, response.text)
        link = self._links()
        self.assertEqual(response.json()['id'], link.id)
        self.assertEqual(link.ca_tag_id, self.tag_persona.ca_tag_id)
        self.assertEqual(link.ca_lettore_id, self.lab.ca_lettore_id)
        self.assertEqual(link.state, 'active')
        self.assertEqual(
            link.date_end, (self.now + timedelta(days=10)).date())
        self.assertTrue(self.lab.remote_update)
        lettore_persona = self.env['ca.lettore_persona'].search([
            ('ca_tag_lettore_id', '=', link.id)])
        self.assertEqual(lettore_persona.ca_persona_id, self.persona)
        self.assertEqual(lettore_persona.state, 'active')

    def test_default_tag_not_yet_enabled(self):
        for _i in range(2):
            response = self._post(**{'ca_tag_persona_id.id': None})
            self.assertEqual(response.status_code, 200, response.text)
        # senza tag esplicito il secondo invio propone un tag diverso
        links = self._links()
        self.assertEqual(len(links), 2)
        self.assertEqual(len(links.ca_tag_id), 2)
        self.assertLessEqual(links.ca_tag_id, self.env['ca.tag_persona'].search([
            ('ca_persona_id', '=', self.persona.id),
            ('state', '=', 'to_give_back')]).ca_tag_id)

    def test_already_enabled(self):
        self.assertEqual(self._post().status_code, 200)
        self.assertRefused(self._post(), self.tag_persona.ca_tag_id.name)
        self.assertEqual(len(self._links()), 1)

    def test_period_beyond_badge(self):
        self.assertRefused(self._post(date_end=fields.Datetime.to_string(
            self.now + timedelta(days=40))),
            'latest end ' + fields.Datetime.to_string(self.tag_persona.date_end))
        self.assertFalse(self._links())

    def test_end_before_start(self):
        self.assertRefused(self._post(date_end=fields.Datetime.to_string(
            self.now - timedelta(hours=2))), 'Date end must be after')
        self.assertFalse(self._links())

    def test_stamping_refused(self):
        self.assertRefused(self._post(**{
            'ca_punto_accesso_id.id': self.punto_accesso_1p001.id}),
            'Local access point not found')
        # anche per chi vede tutti i punti accesso
        self.assertRefused(self._post(token=self.tokentech, **{
            'ca_punto_accesso_id.id': self.punto_accesso_1p001.id}),
            'Local access point not found')

    def test_user_not_allowed_on_access_point(self):
        self.lab.allowed_users = False
        self.assertRefused(self._post(), 'Local access point not found')
        self.assertFalse(self._links())

    def test_technician_sees_every_access_point(self):
        self.lab.allowed_users = False
        response = self._post(token=self.tokentech)
        self.assertEqual(response.status_code, 200, response.text)

    def test_archived_access_point_refused(self):
        self.lab.active = False
        self.assertRefused(self._post(), 'Local access point not found')

    def test_tag_of_another_person_refused(self):
        altra = self.env.ref('inrim_anagrafiche.inrim_demo_ca_persona_5')
        self.assertRefused(self._post(**{'ca_persona_id.id': altra.id}),
                           'Select a valid tag')
        self.assertFalse(self._links())

    def test_returned_tag_refused(self):
        self.tag_persona.set_retuned()
        self.assertRefused(self._post(), 'Select a valid tag')
        self.assertFalse(self._links())

    def test_unknown_person_and_missing_fields(self):
        self.assertRefused(self._post(**{'ca_persona_id.id': 99999999}),
                           'Person not found')
        for field in ('ca_punto_accesso_id.id', 'ca_persona_id.id',
                      'date_start', 'date_end'):
            self.assertRefused(self._post(**{field: None}), field)
        self.assertRefused(self._post(date_start='non-una-data'),
                           'non-una-data')
        self.assertFalse(self._links())

    def test_invalid_token(self):
        self.assertEqual(self._post(token='non-valido').status_code, 401)

    def test_user_without_permission(self):
        utente = self.env['res.users'].create({
            'name': 'Utente sola lettura', 'login': 'lab_ro',
            'group_ids': [(6, 0, [
                self.env.ref('controllo_accessi.ca_base').id])],
        })
        self.env['auth.api.key'].create({
            'name': 'lab_ro', 'user_id': utente.id, 'key': 'lab-ro-key'})
        self.assertEqual(self._post(token='lab-ro-key').status_code, 403)
        self.assertFalse(self._links())

    def test_wizard_still_works(self):
        wizard = self.env['ca.abilita_persona_locale'].create({
            'punto_accesso_id': self.lab.id,
            'persona_id': self.persona.id,
            'ca_tag_persona_id': self.tag_persona.id,
            'date_start': self.now,
            'date_end': self.now + timedelta(days=10),
        })
        self.assertEqual(
            wizard.action_confirm()['type'], 'ir.actions.act_window_close')
        self.assertEqual(len(self._links()), 1)

    def _expire(self, link):
        """Simula un'abilitazione il cui periodo e' finito ieri."""
        today = fields.Date.today()
        link.write({'date_start': today - timedelta(days=5),
                    'date_end': today - timedelta(days=1)})

    def test_expired_enablement_removed_from_reader(self):
        self.assertEqual(self._post().status_code, 200)
        link = self._links()
        self._expire(link)
        self.lab.remote_update = False
        self.env['ca.tag_lettore']._cron_check_validity_tag_reader()
        self.assertFalse(link.active)
        self.assertEqual(link.state, 'expired')
        self.assertTrue(self.lab.remote_update)
        self.assertNotIn(
            link.ca_tag_code,
            [t['idd'] for t in self.lab.get_tags_boby()['tags']])
        lettore_persona = self.env['ca.lettore_persona'].with_context(
            active_test=False).search([('ca_tag_lettore_id', '=', link.id)])
        self.assertEqual(lettore_persona.state, 'expired')
        self.assertFalse(lettore_persona.active)
        # il badge puo' essere riabilitato su un nuovo periodo
        self.assertEqual(self._post().status_code, 200)

    def test_valid_enablement_kept(self):
        self.assertEqual(self._post().status_code, 200)
        link = self._links()
        today = fields.Date.today()
        # oggi e' l'ultimo giorno: ancora valido
        link.write({'date_start': today - timedelta(days=5),
                    'date_end': today})
        self.lab.remote_update = False
        self.env['ca.tag_lettore']._cron_check_validity_tag_reader()
        self.assertTrue(link.active)
        self.assertFalse(self.lab.remote_update)
        self.assertIn(
            link.ca_tag_code,
            [t['idd'] for t in self.lab.get_tags_boby()['tags']])

    def test_stamping_not_touched(self):
        tag_persona = self.env['ca.tag_persona'].create({
            'ca_persona_id': self.persona.id,
            'ca_tag_id': self.env['ca.tag'].create({
                'name': 'TIMBRA-TEST', 'tag_code': 'E00000000TIMBRA1'}).id,
            'date_start': self.now - timedelta(days=1),
            'date_end': self.now + relativedelta(days=30),
        })
        self.punto_accesso_1p001.stamping_attach_tag_persona(tag_persona)
        link = self.env['ca.tag_lettore'].search([
            ('ca_punto_accesso_id', '=', self.punto_accesso_1p001.id),
            ('ca_tag_id', '=', tag_persona.ca_tag_id.id)])
        self._expire(link)
        self.env['ca.tag_lettore']._cron_check_validity_tag_reader()
        self.assertTrue(link.active)
