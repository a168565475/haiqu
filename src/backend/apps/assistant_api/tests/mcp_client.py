import json
import secrets
from uuid import uuid4

from rest_framework.test import APIClient

from ..factory_access import fingerprint, save_binding


def issue_connection(employee, role, *, can_act=False):
    secret = secrets.token_urlsafe(48)
    save_binding(employee, role, fingerprint(secret), can_act)
    return secret


class FactoryMcpClient(APIClient):
    @classmethod
    def for_employee(cls, employee, role, *, can_act=True):
        client = cls()
        secret = issue_connection(employee, role, can_act=can_act)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {secret}')
        return client

    def rpc(self, method, params=None, **headers):
        message = {'jsonrpc': '2.0', 'id': str(uuid4()), 'method': method, 'params': params or {}}
        response = self.post('/mcp/factory', message, format='json',
                             HTTP_ACCEPT='application/json, text/event-stream', **headers)
        if response.status_code == 200:
            body = response.json()
            if body['jsonrpc'] != '2.0' or body['id'] != message['id']:
                raise AssertionError('MCP 协议版本或响应编号与请求不符。')
        return response

    def tool(self, name, **arguments):
        response = self.rpc('tools/call', {'name': name, 'arguments': arguments})
        if response.status_code != 200:
            raise AssertionError((name, response.status_code, response.content))
        result = response.json()['result']
        payload = result['structuredContent']
        if result['isError'] is not (payload['status'] >= 400):
            raise AssertionError((name, result))
        if json.loads(result['content'][0]['text']) != payload:
            raise AssertionError('MCP 的文本和结构化结果不一致。')
        return payload
