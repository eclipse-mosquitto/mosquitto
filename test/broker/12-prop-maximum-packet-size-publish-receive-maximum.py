#!/usr/bin/env python3

# Test whether a PUBLISH to a client that is dropped because it is larger than
# the client's maximum packet size returns its send quota. With a receive
# maximum of 1, a later PUBLISH must still be delivered.
# MQTTv5

from mosq_test_helper import *

def do_test(qos):
    topic = f"12/max/publish/rm{qos}/test/topic"
    props = mqtt5_props.gen_uint32_prop(mqtt5_props.MAXIMUM_PACKET_SIZE, 40)
    props += mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, 1)
    connect_packet = mqtt_packets.gen_connect(f"12-max-publish-rm-qos{qos}", proto_ver=5, properties=props)
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=5)

    mid = 1
    subscribe_packet = mqtt_packets.gen_subscribe(mid, topic, qos, proto_ver=5)
    suback_packet = mqtt_packets.gen_suback(mid, qos, proto_ver=5)

    mid = 1
    publish1_packet = mqtt_packets.gen_publish(topic=topic, mid=mid, qos=qos, payload="12345", proto_ver=5)
    if qos == 1:
        puback1_packet = mqtt_packets.gen_puback(mid, proto_ver=5)
    else:
        pubrec1_packet = mqtt_packets.gen_pubrec(mid, proto_ver=5)
        pubrel1_packet = mqtt_packets.gen_pubrel(mid, proto_ver=5)
        pubcomp1_packet = mqtt_packets.gen_pubcomp(mid, proto_ver=5)

    mid = 2
    publish2_packet = mqtt_packets.gen_publish(topic=topic, mid=mid, qos=qos, payload="5", proto_ver=5)
    if qos == 1:
        puback2_packet = mqtt_packets.gen_puback(mid, proto_ver=5)
    else:
        pubrec2_packet = mqtt_packets.gen_pubrec(mid, proto_ver=5)
        pubrel2_packet = mqtt_packets.gen_pubrel(mid, proto_ver=5)
        pubcomp2_packet = mqtt_packets.gen_pubcomp(mid, proto_ver=5)

    port = mosq_test.get_port()
    broker = MosquittoBroker(port=port)
    with broker:
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        mosq_test.do_send_receive(sock, subscribe_packet, suback_packet)

        if qos == 1:
            mosq_test.do_send_receive(sock, publish1_packet, puback1_packet, "puback 1")
        else:
            mosq_test.do_send_receive(sock, publish1_packet, pubrec1_packet, "pubrec 1")
            mosq_test.do_send_receive(sock, pubrel1_packet, pubcomp1_packet, "pubcomp 1")
        # We shouldn't receive the publish here because it is > MAXIMUM_PACKET_SIZE
        mosq_test.do_ping(sock)

        # The dropped message must not keep the only send quota slot
        if qos == 1:
            sock.send(publish2_packet)
            mosq_test.receive_unordered(sock, puback2_packet, publish2_packet, "puback 2/publish2")
        else:
            mosq_test.do_send_receive(sock, publish2_packet, pubrec2_packet, "pubrec 2")
            sock.send(pubrel2_packet)
            mosq_test.receive_unordered(sock, pubcomp2_packet, publish2_packet, "pubcomp 2/publish2")


if __name__ == '__main__':
    do_test(qos=1)
    do_test(qos=2)
