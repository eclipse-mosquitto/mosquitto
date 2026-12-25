#!/usr/bin/env python3

# Test whether the Remaining Length in the fixed header is rejected when it is
# encoded over more bytes than necessary, as required by [MQTT-1.5.5-1].
#
# packet__read_varint() already rejects overlong encodings, but the Remaining
# Length is decoded inline in packet__read_single() and used to miss that check.
# Overlong encodings also made the incoming packet size check under-estimate the
# size of the packet on the wire.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig
from mosquitto_broker import MosquittoBroker


def do_connect_raw(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    sock.connect(("127.0.0.1", port))
    return sock


def expect_closed(sock, name):
    """A malformed fixed header must close the connection without a reply."""
    try:
        data = sock.recv(64)
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
        data = b""
    if data != b"":
        raise mosq_test.TestError(f"{name}: unexpected response {data.hex()}")
    sock.close()


def overlong_remaining_length(packet):
    """Re-encode the Remaining Length of a packet that uses a single byte for it
    as a 4 byte overlong encoding, leaving the body untouched."""
    body = packet[2:]
    rl = packet[1]
    assert rl < 128
    return bytes([packet[0], rl | 0x80, 0x80, 0x80, 0x00]) + body


def do_test():
    port = mosq_test.get_port()
    broker_config = BrokerConfig(
        listeners=[ListenerConfig(port=port)],
        allow_anonymous=True,
    )
    broker = MosquittoBroker(config=broker_config)
    with broker:
        connect_packet = mqtt_packets.gen_connect("overlong-rl", proto_ver=5)
        connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=5)

        # Control: the minimal Remaining Length encoding is accepted.
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        sock.close()

        # CONNECT with the Remaining Length written over 4 bytes (the same
        # value that fits in 1 byte). The broker must reject it as malformed
        # rather than answer with a CONNACK.
        sock = do_connect_raw(port)
        sock.send(overlong_remaining_length(connect_packet))
        expect_closed(sock, "CONNECT with 4 byte Remaining Length")

        # Same, with the 2 byte overlong encoding.
        sock = do_connect_raw(port)
        sock.send(bytes([connect_packet[0], connect_packet[1] | 0x80, 0x00]) + connect_packet[2:])
        expect_closed(sock, "CONNECT with 2 byte Remaining Length")

        # PINGREQ with Remaining Length 0 written as 0x80 0x80 0x80 0x00, on an
        # otherwise valid session.
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        sock.send(b"\xc0\x80\x80\x80\x00")
        expect_closed(sock, "PINGREQ with 4 byte Remaining Length")

        # Control: a valid session still works after all of the above.
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        mosq_test.do_ping(sock)
        sock.close()


do_test()
