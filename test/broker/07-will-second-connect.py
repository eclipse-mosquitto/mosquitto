#!/usr/bin/env python3

# A client that sends a second CONNECT on an existing connection must be
# disconnected as a protocol error, but that is an abnormal disconnect: its
# will must be published and its persistent session must be kept.

from mosq_test_helper import *


def do_test(proto_ver):
    connect1_packet = mqtt_packets.gen_connect("will-second-connect-helper", proto_ver=proto_ver)
    connack1_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)

    mid = 1
    subscribe1_packet = mqtt_packets.gen_subscribe(mid, "will/second/connect", 0, proto_ver=proto_ver)
    suback1_packet = mqtt_packets.gen_suback(mid, 0, proto_ver=proto_ver)

    connect2_packet = mqtt_packets.gen_connect("will-second-connect", will_topic="will/second/connect", will_payload=b"will msg", clean_session=False, proto_ver=proto_ver, session_expiry=60)
    connack2a_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
    connack2b_packet = mqtt_packets.gen_connack(rc=0, flags=1, proto_ver=proto_ver)

    will_packet = mqtt_packets.gen_publish("will/second/connect", qos=0, payload="will msg", proto_ver=proto_ver)

    connect2_packet_resume = mqtt_packets.gen_connect("will-second-connect", clean_session=False, proto_ver=proto_ver, session_expiry=60)
    connect2_packet_clear = mqtt_packets.gen_connect("will-second-connect", proto_ver=proto_ver)

    port = mosq_test.get_port()
    broker = MosquittoBroker(port=port)
    with broker:
        sock1 = mosq_test.do_client_connect(connect1_packet, connack1_packet, timeout=30, port=port, connack_error="connack1")
        mosq_test.do_send_receive(sock1, subscribe1_packet, suback1_packet, "suback")

        sock2 = mosq_test.do_client_connect(connect2_packet, connack2a_packet, timeout=30, port=port)
        # Second CONNECT on the same connection is a protocol error
        sock2.send(connect2_packet)
        mosq_test.expect_packet(sock1, "will", will_packet)
        sock2.close()

        # The persistent session must still exist
        sock2 = mosq_test.do_client_connect(connect2_packet_resume, connack2b_packet, timeout=30, port=port, connack_error="connack2")
        sock2.close()
        sock1.close()

        sock2 = mosq_test.do_client_connect(connect2_packet_clear, connack1_packet, timeout=30, port=port, connack_error="connack clear")
        sock2.close()


if __name__ == '__main__':
    do_test(proto_ver=4)
    do_test(proto_ver=5)
