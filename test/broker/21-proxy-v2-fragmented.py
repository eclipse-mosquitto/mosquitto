#!/usr/bin/env python3

# Check that a PROXY v2 header is accepted when it arrives over more than one
# read, and that TLVs following an AF_UNIX address block are parsed from the
# correct offset.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig
from matchers import Contains
from mosquitto_broker import MosquittoBroker
from proxy_helper import *
import socket
import time

mosq_test.require_features(["WITH_WEBSOCKETS", "WITH_WEBSOCKETS_BUILTIN"])

signature = b"\x0d\x0a\x0d\x0a\x00\x0d\x0a\x51\x55\x49\x54\x0a"

def proxy_header(fam, data):
    l = len(data)
    return signature + bytes([PROXY_VER | PROXY_CMD_PROXY, fam, (l&0xFF00)>>8, l&0xFF]) + data

def send_in_parts(port, parts):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(5)
    sock.connect(("localhost", port))
    for p in parts:
        sock.send(p)
        # Give the broker time to read each part separately
        time.sleep(0.2)
    return sock

def do_connect(port, client_id, parts):
    connect_packet = mqtt_packets.gen_connect(client_id, keepalive=42, clean_session=False, proto_ver=5)
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=5)
    sock = send_in_parts(port, parts)
    mosq_test.do_send_receive(sock, connect_packet, connack_packet, "connack")
    mosq_test.do_ping(sock)
    sock.close()

port = mosq_test.get_port()
broker_config = BrokerConfig(
    listeners=[
        ListenerConfig(
            port=port,
            enable_proxy_protocol=2,
        )
    ],
    allow_anonymous=True,
    log_type="all",
)
broker = MosquittoBroker(config=broker_config)
with broker:
    # IPv4 192.0.2.1:1234 -> 192.0.2.2:1883
    ipv4 = b"\xc0\x00\x02\x01" + b"\xc0\x00\x02\x02" + b"\x04\xd2" + b"\x07\x5b"
    hdr = proxy_header(PROXY_FAM_IPV4 | PROXY_PROTO_TCP, ipv4)

    # Fixed header split in the middle of the signature
    do_connect(port, "proxy-split-fixed", [hdr[0:6], hdr[6:]])

    # Address block split after the fixed header and inside the address
    do_connect(port, "proxy-split-addr", [hdr[0:16], hdr[16:22], hdr[22:]])

    # AF_UNIX address block followed by a NOOP TLV
    unix = b"/path".ljust(108, b"\x00") + b"\x00"*108 + b"\x04\x00\x00"
    hdr = proxy_header(PROXY_FAM_UNIX | PROXY_PROTO_TCP, unix)
    do_connect(port, "proxy-unix-tlv", [hdr])

broker.check_log(Contains("New client connected from 192.0.2.1:1234 as proxy-split-fixed (p5, c0, k42)."))
broker.check_log(Contains("New client connected from 192.0.2.1:1234 as proxy-split-addr (p5, c0, k42)."))
broker.check_log(Contains("New client connected from /path:0 as proxy-unix-tlv (p5, c0, k42)."))
