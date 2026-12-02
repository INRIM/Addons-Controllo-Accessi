import logging

from odoo import http

from .api_controller_inrim import InrimApiController, BadRequest

logger = logging.getLogger(__name__)

class InrimApiPuntoAccesso(InrimApiController):

    @http.route('/api/punto_accesso', auth="none", type='http', methods=['GET'],
                csrf=False)
    def api_get_ca_punto_accesso(self, **params):
        self.check_token('ca.punto_accesso', 'read')
        return self.handle_response(
            *self.model.rest_get(params), is_list=True)

    @http.route('/api/punto_accesso', auth="none", type='http', methods=['PUT'],
                csrf=False, readonly=False)
    def api_put_ca_punto_accesso(self):
        self.check_token('ca.punto_accesso', 'write')
        data = self.check_and_decode_body()
        try:
            return self.handle_response(*self.model.rest_put(data))
        except Exception as e:
            raise BadRequest(str(e))

    @http.route('/api/punto_accesso/add_persona_tag', auth="none", type='http', methods=['POST'],
                csrf=False, readonly=False)
    def api_post_ca_exc_add_persona_tag(self):
        self.check_token('ca.punto_accesso', 'create')
        data = self.check_and_decode_body()
        try:
            return self.handle_response(*self.model.execute_method('add_persona_tag', data))
        except Exception as e:
            logger.error(e, exc_info=True)
            raise BadRequest(str(e))

    @http.route('/api/punto_accesso/add_local_access', auth="none", type='http',
                methods=['POST'], csrf=False, readonly=False)
    def api_post_add_local_access(self):
        # stessi permessi del wizard "Abilita Persona locale"
        self.check_token('ca.abilita_persona_locale', 'create')
        data = self.check_and_decode_body()
        try:
            return self.handle_response(
                *self.model.execute_method('add_local_access', data))
        except Exception as e:
            logger.error(e, exc_info=True)
            raise BadRequest(str(e))
