#!/usr/bin/env python3

# Test whether a client subscribed to a topic receives its own message sent to that topic.

from mosq_test_helper import *

mosq_test.require_features(["WITH_PERSISTENCE"])

def write_config(filename, port):
    with open(filename, 'w') as f:
        f.write("listener %d\n" % (port))
        f.write("allow_anonymous true\n")
        f.write("persistence true\n")
        f.write("persistence_file mosquitto-%d.db\n" % (port))

def do_test(proto_ver, clean_start=False, session_expiry=60, queued=False):
    port = mosq_test.get_port()
    conf_file = os.path.basename(__file__).replace('.py', '.conf')
    write_config(conf_file, port)

    rc = 1
    mid = 530
    connect_packet = mqtt_packets.gen_connect(
        "persistent-subscription-test", clean_session=clean_start, proto_ver=proto_ver, session_expiry=session_expiry
    )
    reconnect_packet = mqtt_packets.gen_connect(
        "persistent-subscription-test", clean_session=False, proto_ver=proto_ver, session_expiry=60
    )
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
    connack_packet2 = mqtt_packets.gen_connack(rc=0, flags=int(session_expiry > 0), proto_ver=proto_ver)

    subscribe_packet = mqtt_packets.gen_subscribe(mid, "subpub/qos1", 1, proto_ver=proto_ver)
    suback_packet = mqtt_packets.gen_suback(mid, 1, proto_ver=proto_ver)

    mid = 300
    publish_packet = mqtt_packets.gen_publish("subpub/qos1", qos=1, mid=mid, payload="message", proto_ver=proto_ver)
    if session_expiry > 0:
        puback_packet = mqtt_packets.gen_puback(mid, proto_ver=proto_ver)
    else:
        puback_packet = mqtt_packets.gen_puback(mid, proto_ver=proto_ver, reason_code=mqtt5_rc.NO_MATCHING_SUBSCRIBERS)

    mid = 2 if queued else 1
    publish_packet2 = mqtt_packets.gen_publish("subpub/qos1", qos=1, mid=mid, payload="message", proto_ver=proto_ver)

    if os.path.exists('mosquitto-%d.db' % (port)):
        os.unlink('mosquitto-%d.db' % (port))

    broker = mosq_test.start_broker(filename=os.path.basename(__file__), use_conf=True, port=port)

    (stdo1, stde1) = ("", "")
    try:
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, timeout=20, port=port)
        mosq_test.do_send_receive(sock, subscribe_packet, suback_packet, "suback")

        if queued:
            sock.close()
            helper = mqtt_packets.gen_connect("helper", proto_ver=proto_ver)
            sock = mosq_test.do_client_connect(helper, connack_packet, port=port)
            publish = mqtt_packets.gen_publish("subpub/qos1", qos=1, mid=1, payload="queued", proto_ver=proto_ver)
            puback = mqtt_packets.gen_puback(1, proto_ver=proto_ver)
            mosq_test.do_send_receive(sock, publish, puback, "puback helper")

        mosq_test.terminate_broker(broker)
        if mosq_test.wait_for_subprocess(broker):
            print("broker not terminated")
            if rc == 0: rc=1
        (stdo1, stde1) = broker.communicate()
        sock.close()
        broker = mosq_test.start_broker(filename=os.path.basename(__file__), use_conf=True, port=port)

        sock = mosq_test.do_client_connect(reconnect_packet, connack_packet2, timeout=20, port=port)
        if queued:
            mosq_test.do_receive_send(sock, publish, puback, "queued publish")

        if session_expiry > 0:
            sock.send(publish_packet)
            mosq_test.receive_unordered(sock, puback_packet, publish_packet2, "puback/publish2")
        else:
            mosq_test.do_send_receive(sock, publish_packet, puback_packet, "puback no subscribers")
        rc = 0

        sock.close()
    except mosq_test.TestError:
        pass
    finally:
        os.remove(conf_file)
        mosq_test.terminate_broker(broker)
        if mosq_test.wait_for_subprocess(broker):
            print("broker not terminated")
            if rc == 0: rc=1
        if os.path.exists('mosquitto-%d.db' % (port)):
            os.unlink('mosquitto-%d.db' % (port))
        if rc:
            print(mosq_test.broker_log(broker))
            print(f"{proto_ver=} {clean_start=} {session_expiry=} {queued=}")
            exit(rc)


do_test(proto_ver=4)
do_test(proto_ver=5)
do_test(proto_ver=5, session_expiry=0)
do_test(proto_ver=5, clean_start=False, queued=True)
do_test(proto_ver=5, clean_start=True, queued=True)
exit(0)

