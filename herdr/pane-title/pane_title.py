#!/usr/bin/env python3
"""Shows the terminal title of each herdr pane on its border; runs until the herdr server exits."""
import json
import os
import socket


def request(method, params):
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(os.environ['HERDR_SOCKET_PATH'])
    sock.sendall(json.dumps({'id': method, 'method': method, 'params': params}).encode() + b'\n')
    return sock.makefile(encoding='utf-8')


def call(method, params):
    with request(method, params) as reply:
        return json.loads(reply.readline())


def sync(pane):
    # A name given by hand (label) wins, from the next title change on: a rename sends no pane.updated
    title = None if pane.get('label') else pane.get('terminal_title_stripped')
    if title != pane.get('title'):
        change = {'title': title} if title else {'clear_title': True}
        call('pane.report_metadata', {'pane_id': pane['pane_id'], 'source': 'tia.pane-title', **change})


def follow():
    with request('events.subscribe', {'subscriptions': [{'type': 'pane.updated'}]}) as events:
        events.readline()  # the acknowledgement
        for pane in call('pane.list', {})['result']['panes']:
            sync(pane)
        for line in events:
            event = json.loads(line)
            if 'error' in event:  # events_lost: subscribe again
                return
            sync(event['data']['pane'])
    raise SystemExit  # the server closed the socket


if __name__ == '__main__':
    while True:
        follow()
