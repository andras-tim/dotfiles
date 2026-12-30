"""Client of a running KeePassXC (keepassxc-browser protocol over its unix socket), shared by the tia-*-credentials
scripts. Lookups search every open database that is paired. KeePassXC asks the owner about an entry that is not allowed
for the URL yet, and remembers the answer.
"""

import base64
import json
import os
import socket
import sys
from functools import lru_cache
from typing import List, Optional, Tuple

SOCKET_PATH = 'app/org.keepassxc.KeePassXC/org.keepassxc.KeePassXC.BrowserServer'
KEYRING_SERVICE = 'keepassxc-client'
TIMEOUT = 10
CONFIRM_TIMEOUT = 120  # the owner may have to answer a dialog in KeePassXC

ERROR_DATABASE_NOT_OPENED = 1
ERROR_ASSOCIATION_FAILED = 8
ERROR_NO_LOGINS_FOUND = 15


class KeepassxcError(Exception):
    """Never holds content of a reply, only the error text of KeePassXC or our own."""

    def __init__(self, message: str, code: Optional[int] = None):
        super().__init__(message)
        self.code = code


class KeepassxcSession:
    """One connection with its own key exchange, so it is safe to use after a fork."""

    def __init__(self, timeout: Optional[float] = TIMEOUT):
        try:
            import nacl.public
        except ImportError as e:
            raise KeepassxcError('PyNaCl is not installed: {}'.format(e))
        self._nacl = nacl.public
        self._secret_key = nacl.public.PrivateKey.generate()
        self._public_key = base64.b64encode(bytes(self._secret_key.public_key)).decode()
        self._client_id = base64.b64encode(os.urandom(24)).decode()
        self._timeout = timeout
        self._socket = None
        self._buffer = ''
        self._box = None

    def __enter__(self):
        runtime_dir = os.environ.get('XDG_RUNTIME_DIR') or '/run/user/{}'.format(os.getuid())
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.settimeout(self._timeout)
        try:
            self._socket.connect(os.path.join(runtime_dir, SOCKET_PATH))
            self._exchange_keys()
        except OSError as e:
            self._socket.close()
            raise KeepassxcError('KeePassXC is not running or its browser integration is off: {}'.format(e))
        except Exception:
            self._socket.close()
            raise
        return self

    def __exit__(self, *_):
        self._socket.close()

    def associate(self, id_key: str) -> str:
        """Pair with the active database: KeePassXC asks for a name, which is returned."""
        return self._request('associate', key=self._public_key, idKey=id_key)['id']

    def test_associate(self, name: str, id_key: str) -> None:
        try:
            self._request('test-associate', id=name, key=id_key)
        except KeepassxcError as e:
            if e.code == ERROR_ASSOCIATION_FAILED:
                raise KeepassxcError('the active database of KeePassXC is not paired with this client', e.code)
            if e.code == ERROR_DATABASE_NOT_OPENED:
                raise KeepassxcError('the active database of KeePassXC is locked, or none is open', e.code)
            raise

    def get_logins(self, url: str, name: str, id_key: str) -> List[dict]:
        self._timeout = CONFIRM_TIMEOUT
        self._socket.settimeout(self._timeout)
        try:
            reply = self._request('get-logins', id=name, url=url, submitUrl=url, keys=[{'id': name, 'key': id_key}])
        except KeepassxcError as e:
            if e.code == ERROR_NO_LOGINS_FOUND:
                return []
            raise
        if not reply.get('entries'):
            # Not "no such entry" (that is an error code): access was not granted, e.g. a dialog is still open.
            raise KeepassxcError('there is a matching entry, but access to it was not granted in KeePassXC (denied, or '
                                 'another request was waiting for an answer: allow it with "Remember", then try again)')
        return reply['entries']

    def _exchange_keys(self):
        nonce = self._nonce()
        self._send({'action': 'change-public-keys', 'publicKey': self._public_key,
                    'nonce': base64.b64encode(nonce).decode(), 'clientID': self._client_id})
        reply = self._receive('change-public-keys')
        self._box = self._nacl.Box(self._secret_key, self._nacl.PublicKey(base64.b64decode(reply['publicKey'])))

    def _request(self, action: str, **params) -> dict:
        nonce = self._nonce()
        message = json.dumps(dict(params, action=action)).encode()
        self._send({
            'action': action,
            'message': base64.b64encode(self._box.encrypt(message, nonce).ciphertext).decode(),
            'nonce': base64.b64encode(nonce).decode(),
            'clientID': self._client_id,
            'triggerUnlock': 'false',
        })
        reply = self._receive(action)
        expected = _increment(nonce)
        if base64.b64decode(reply.get('nonce', '')) != expected:
            raise KeepassxcError('unexpected nonce in the reply')
        try:
            return json.loads(self._box.decrypt(base64.b64decode(reply['message']), expected))
        except Exception as e:  # a JSON error would quote the content
            raise KeepassxcError('unreadable reply: {}'.format(type(e).__name__)) from None

    def _nonce(self) -> bytes:
        return os.urandom(self._nacl.Box.NONCE_SIZE)

    def _send(self, message: dict):
        self._socket.sendall(json.dumps(message).encode())

    def _receive(self, action: str) -> dict:
        while True:
            message = self._next_message()
            if message.get('action') != action:
                continue  # a broadcast, e.g. a database was locked or another tab became active
            if message.get('error') or message.get('errorCode'):
                raise KeepassxcError(message.get('error') or 'error', int(message.get('errorCode') or 0))
            return message

    def _next_message(self) -> dict:
        while True:
            text = self._buffer.lstrip()
            if text:
                try:
                    message, end = json.JSONDecoder().raw_decode(text)
                    self._buffer = text[end:]
                    return message
                except ValueError:
                    pass  # incomplete yet
            try:
                data = self._socket.recv(1024 * 1024)
            except socket.timeout:
                raise KeepassxcError('no answer from KeePassXC in {} s'.format(self._timeout)) from None
            if not data:
                raise KeepassxcError('KeePassXC closed the connection')
            self._buffer = text + data.decode('ascii', 'replace')


def _increment(nonce: bytes) -> bytes:
    value = (int.from_bytes(nonce, 'little') + 1) % (1 << (8 * len(nonce)))
    return value.to_bytes(len(nonce), 'little')


def _keyring():
    """Prefer the Secret Service: with KWallet present the choice of keyring depends on the Python environment, and a
    virtualenv would not see what the system Python stored."""
    import keyring
    from keyring.backends import SecretService
    if not os.environ.get('PYTHON_KEYRING_BACKEND') and SecretService.Keyring.viable:
        return SecretService.Keyring()
    return keyring.get_keyring()


@lru_cache()
def load_association() -> Tuple[str, str]:
    keyring = _keyring()
    name = keyring.get_password(KEYRING_SERVICE, 'name')
    id_key = keyring.get_password(KEYRING_SERVICE, 'id_key')
    if not name or not id_key:
        raise KeepassxcError('not paired with KeePassXC yet')
    return name, id_key


def get_logins(url: str) -> List[dict]:
    """Return the matching entries ('login', 'password', ...), best URL match first."""
    association = load_association()
    with KeepassxcSession() as session:
        session.test_associate(*association)
        return session.get_logins(url, *association)


def associate() -> str:
    """Pair the active database. All databases share one key and one name, so any of them may be the active one."""
    keyring = _keyring()
    name = keyring.get_password(KEYRING_SERVICE, 'name')
    id_key = keyring.get_password(KEYRING_SERVICE, 'id_key')
    if not id_key:
        id_key = base64.b64encode(os.urandom(32)).decode()
        keyring.set_password(KEYRING_SERVICE, 'id_key', id_key)

    if name:
        with KeepassxcSession() as session:
            try:
                session.test_associate(name, id_key)
                return 'the active database is already paired as {!r}'.format(name)
            except KeepassxcError as e:
                if e.code != ERROR_ASSOCIATION_FAILED:
                    raise
        print('Type this name in the dialog of KeePassXC: {}'.format(name), flush=True)
    else:
        print('Give a name in the dialog of KeePassXC; every other database needs the same one.', flush=True)

    with KeepassxcSession(timeout=None) as session:
        given = session.associate(id_key)
    if name and given != name:
        raise KeepassxcError('paired as {!r} instead of {!r}, so it does not work: remove it in the database settings '
                             '(Browser Integration) and pair again'.format(given, name))
    keyring.set_password(KEYRING_SERVICE, 'name', given)
    return 'the active database is paired as {!r}'.format(given)


def forget() -> str:
    """Drop our side of the pairing. The protocol has no request to remove the other side from the databases."""
    keyring = _keyring()
    name = keyring.get_password(KEYRING_SERVICE, 'name')
    found = [key for key in ('name', 'id_key') if keyring.get_password(KEYRING_SERVICE, key)]
    for key in found:
        keyring.delete_password(KEYRING_SERVICE, key)
    if not found:
        return 'nothing to forget'
    return ('forgotten; remove {} by hand from each database: Database Settings > Browser Integration'
            .format(repr(name) if name else 'the key'))
