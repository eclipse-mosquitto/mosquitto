#!/usr/bin/env python3
# MQTT replies must not inherit the opcode of an incoming continuation frame.
from mosq_test_helper import *
from broker_config import BrokerConfig, ListenerConfig

mosq_test.require_features(['WITH_WEBSOCKETS', 'WITH_WEBSOCKETS_BUILTIN'])


def frame(payload, opcode=2, final=True):
    mask = b'1234'
    assert len(payload) < 126
    return (
        bytes([(0x80 if final else 0) | opcode, 0x80 | len(payload)])
        + mask
        + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    )


def exact(sock, count):
    data = b''
    while len(data) < count:
        part = sock.recv(count - len(data))
        assert part, 'unexpected EOF'
        data += part
    return data


def reply(sock, opcode, payload):
    header = exact(sock, 2)
    assert header[0] == 0x80 | opcode, (header, opcode)
    assert header[1] == len(payload), (header, payload)
    assert exact(sock, len(payload)) == payload


port = mosq_test.get_port()
config = BrokerConfig(
    listeners=[ListenerConfig(port=port, protocol='websockets')], allow_anonymous=True
)
with MosquittoBroker(config=config):
    with socket.create_connection(('127.0.0.1', port), timeout=5) as sock:
        sock.sendall(
            b'GET /mqtt HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n'
            b'Connection: Upgrade\r\nSec-WebSocket-Key: 1JaITHdgDZVd/4OE2AzTTA==\r\n'
            b'Sec-WebSocket-Protocol: mqtt\r\nSec-WebSocket-Version: 13\r\n\r\n'
        )
        response = b''
        while not response.endswith(b'\r\n\r\n'):
            response += exact(sock, 1)
        assert response.startswith(b'HTTP/1.1 101 ')
        sock.sendall(frame(mqtt_packets.gen_connect('fragment-reply', proto_ver=4)))
        reply(sock, 2, mqtt_packets.gen_connack(rc=0))
        # Normal binary and ping/pong controls before the fragmented case.
        sock.sendall(frame(mqtt_packets.gen_pingreq()))
        reply(sock, 2, mqtt_packets.gen_pingresp())
        sock.sendall(frame(b'control', opcode=9))
        reply(sock, 10, b'control')

        first = mqtt_packets.gen_publish('fragment/reply', qos=1, mid=1, payload='one')
        second = mqtt_packets.gen_publish('fragment/reply', qos=1, mid=2, payload='two')
        sock.sendall(frame(first[:-1], final=False))
        continuation = frame(first[-1:] + second, opcode=0)
        # Finish the first MQTT message, leaving the WebSocket frame incomplete.
        # Waiting for PUBACK synchronises this test without a timing sleep.
        sock.sendall(continuation[:7])
        reply(sock, 2, mqtt_packets.gen_puback(1))
        sock.sendall(continuation[7:])
        reply(sock, 2, mqtt_packets.gen_puback(2))
        sock.sendall(frame(b'after', opcode=9))
        reply(sock, 10, b'after')
        sock.sendall(frame(mqtt_packets.gen_pingreq()))
        reply(sock, 2, mqtt_packets.gen_pingresp())
