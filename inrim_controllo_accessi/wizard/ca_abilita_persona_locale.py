import logging

from odoo import models, fields, api, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class CaAbilitaPersonaLocale(models.TransientModel):
    _name = 'ca.abilita_persona_locale'
    _inherit = "ca.model.base.mixin"
    _description = 'Abilita Persona locale'

    punto_accesso_id = fields.Many2one(
        "ca.punto_accesso", required=True,
        domain=[('typology', '=', 'local_access')],
        string="Access Point"
    )
    persona_id = fields.Many2one("ca.persona")
    referente_id = fields.Many2one(
        'ca.persona', string='Reference person', index=True,
        domain=[('is_internal', '=', True), ("present", "=", "yes")]
    )
    ca_tag_persona_id = fields.Many2one(
        'ca.tag_persona', string="Person Tag",
        compute="_compute_tag_persona", store=True, readonly=False,
        domain="[('ca_persona_id', '=', persona_id), "
               "('state', '=', 'to_give_back')]")
    allowed_date_start = fields.Datetime(
        related="ca_tag_persona_id.date_start", readonly=True)
    allowed_date_end = fields.Datetime(
        related="ca_tag_persona_id.date_end", readonly=True)
    date_start = fields.Datetime(required=True, default=fields.Datetime.now)
    date_end = fields.Datetime(required=True)

    def _get_tag_lettore_attivo(self, tag_persona):
        """Abilitazione gia' presente per questo tag sul lettore del punto
        accesso. Una persona puo' avere piu' tag validi: il controllo va fatto
        sul tag, non sulla persona."""
        self.ensure_one()
        if not tag_persona or not self.punto_accesso_id.ca_lettore_id:
            return self.env['ca.tag_lettore']
        return self.env['ca.tag_lettore'].search([
            ('ca_lettore_id', '=', self.punto_accesso_id.ca_lettore_id.id),
            ('ca_tag_id', '=', tag_persona.ca_tag_id.id),
            ('state', 'not in', ['expired']),
            ('active', '=', True),
        ], limit=1)

    @api.depends('persona_id', 'punto_accesso_id')
    def _compute_tag_persona(self):
        for record in self:
            if not record.persona_id:
                record.ca_tag_persona_id = False
                continue
            tag_persona_ids = self.env['ca.tag_persona'].search([
                ('ca_persona_id', '=', record.persona_id.id),
                ('state', '=', 'to_give_back'),
            ])
            # propone il primo tag della persona non ancora abilitato
            record.ca_tag_persona_id = next(
                (tp for tp in tag_persona_ids
                 if not record._get_tag_lettore_attivo(tp)),
                tag_persona_ids[:1]
            )

    @api.onchange('ca_tag_persona_id', 'punto_accesso_id')
    def _onchange_tag_persona_id(self):
        for record in self:
            if record._get_tag_lettore_attivo(record.ca_tag_persona_id):
                return {'warning': {
                    'title': _('Warning'),
                    'message': _(
                        'Tag %s already allowed on this access point, '
                        'select another tag of the person'
                    ) % record.ca_tag_persona_id.ca_tag_id.name,
                }}

    @api.constrains('date_start', 'date_end')
    def _check_date(self):
        for record in self:
            if record.date_end and record.date_start:
                if record.date_start > record.date_end:
                    raise UserError(
                        _('Date end must be after date start'))
                if not record.allowed_date_start or not record.allowed_date_end:
                    continue
                if (
                        record.date_end < record.allowed_date_start or
                        record.date_start > record.allowed_date_end or
                        record.date_end > record.allowed_date_end
                ):
                    raise UserError(_(
                        'The period must be within the validity of tag %(tag)s: '
                        'from %(start)s to %(end)s (UTC), latest end %(end)s',
                        tag=record.ca_tag_persona_id.ca_tag_id.name,
                        start=fields.Datetime.to_string(
                            record.allowed_date_start),
                        end=fields.Datetime.to_string(
                            record.allowed_date_end),
                    ))

    def abilita(self):
        """Abilita il tag sul lettore del punto accesso.

        :return: il record ca.tag_lettore creato
        """
        self.ensure_one()
        if not self.ca_tag_persona_id:
            raise UserError(_('Select a valid tag for the person'))
        if self._get_tag_lettore_attivo(self.ca_tag_persona_id):
            raise UserError(_(
                'Tag %s already allowed on this access point'
            ) % self.ca_tag_persona_id.ca_tag_id.name)
        tag_lettore = self.env['ca.tag_lettore'].create({
            'ca_lettore_id': self.punto_accesso_id.ca_lettore_id.id,
            'ca_tag_id': self.ca_tag_persona_id.ca_tag_id.id,
            'date_start': self.date_start,
            'date_end': self.date_end,
            'ca_punto_accesso_id': self.punto_accesso_id.id
        })
        self.env['ca.lettore_persona'].elabora_persone_tag_lettore(
            tag_lettore)
        return tag_lettore

    def action_confirm(self):
        self.abilita()
        return {'type': 'ir.actions.act_window_close'}

    def rest_boby_hint(self):
        return {
            "ca_punto_accesso_id.id": 1,
            "ca_persona_id.id": 1,
            "ca_tag_persona_id.id": "opzionale, default il primo tag "
                                    "della persona non ancora abilitato",
            "date_start": "2024-01-01 00:00:00",
            "date_end": "2024-12-31 00:00:00",
        }

    def rest_eval_body(self, body):
        return super().rest_eval_body(body, [
            'ca_punto_accesso_id.id', 'ca_persona_id.id',
            'date_start', 'date_end'
        ])

    def add_local_access(self, body: dict):
        """Esegue da API le stesse operazioni del wizard. I vincoli che nella
        form sono domini vanno verificati qui."""
        try:
            # check_token imposta active_test=False: i record archiviati non
            # vanno considerati, come nella form. Il savepoint evita di
            # lasciare abilitazioni parziali: l'errore diventa una risposta 400
            with self.env.cr.savepoint():
                tag_lettore = self.with_context(
                    active_test=True)._add_local_access(body)
            return {'success': True, 'data': tag_lettore, 'message': ''}
        except Exception as e:
            logger.error(f"add_local_access Error {e}", exc_info=True)
            return {'success': False, 'data': {}, 'message': str(e)}

    @api.model
    def _parse_body_datetime(self, body, key):
        try:
            return fields.Datetime.to_datetime(body[key])
        except (ValueError, TypeError):
            raise UserError(_('Invalid date %s: %s') % (key, body[key]))

    def _add_local_access(self, body: dict):
        punto_accesso = self.env['ca.punto_accesso'].search([
            ('id', '=', int(body['ca_punto_accesso_id.id'])),
            ('typology', '=', 'local_access'),
        ])
        if not punto_accesso:
            raise UserError(_('Local access point not found'))
        persona = self.env['ca.persona'].search([
            ('id', '=', int(body['ca_persona_id.id'])),
        ])
        if not persona:
            raise UserError(_('Person not found'))
        vals = {
            'punto_accesso_id': punto_accesso.id,
            'persona_id': persona.id,
            'date_start': self._parse_body_datetime(body, 'date_start'),
            'date_end': self._parse_body_datetime(body, 'date_end'),
        }
        if body.get('ca_tag_persona_id.id'):
            tag_persona = self.env['ca.tag_persona'].search([
                ('id', '=', int(body['ca_tag_persona_id.id'])),
                ('ca_persona_id', '=', persona.id),
                ('state', '=', 'to_give_back'),
            ])
            if not tag_persona:
                raise UserError(_('Select a valid tag for the person'))
            vals['ca_tag_persona_id'] = tag_persona.id
        return self.create(vals).abilita()
