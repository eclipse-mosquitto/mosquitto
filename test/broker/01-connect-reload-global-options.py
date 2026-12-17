#!/usr/bin/env python3

# Test whether the global limits are applied when the config is reloaded.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig
from mosquitto_broker import MosquittoBroker


def write_config(port, **options):
    with open(f"{port}.conf", "wt") as f:
        f.write(str(BrokerConfig(listeners=[ListenerConfig(port=port)], allow_anonymous=True, **options)))


def reload_config(broker, port, **options):
    write_config(port, **options)
    broker.reload()
    time.sleep(0.5)


def gen_connack(max_packet_size, receive_maximum, keepalive=None, retain_available=None):
    props = b""
    if keepalive is not None:
        props += mqtt5_props.gen_uint16_prop(mqtt5_props.SERVER_KEEP_ALIVE, keepalive)
    props += mqtt5_props.gen_uint16_prop(mqtt5_props.TOPIC_ALIAS_MAXIMUM, 10)
    if retain_available is not None:
        props += mqtt5_props.gen_byte_prop(mqtt5_props.RETAIN_AVAILABLE, retain_available)
    props += mqtt5_props.gen_uint32_prop(mqtt5_props.MAXIMUM_PACKET_SIZE, max_packet_size)
    props += mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, receive_maximum)
    return mqtt_packets.gen_connack(rc=0, proto_ver=5, properties=props, property_helper=False)


def test_connack_values():
    connect_packet = mqtt_packets.gen_connect("reload-connack", keepalive=300, proto_ver=5)

    port = mosq_test.get_port()
    broker = MosquittoBroker(config=BrokerConfig(listeners=[ListenerConfig(port=port)], allow_anonymous=True,
        max_packet_size=1000, max_inflight_messages=5, max_keepalive=60, retain_available=False))
    with broker:
        sock = mosq_test.do_client_connect(connect_packet, gen_connack(1000, 5, 60, 0), port=port)
        sock.close()

        reload_config(broker, port, max_packet_size=2000, max_inflight_messages=10, max_keepalive=120)
        sock = mosq_test.do_client_connect(connect_packet, gen_connack(2000, 10, 120), port=port)
        sock.close()

        # Options removed from the config go back to their defaults
        reload_config(broker, port)
        sock = mosq_test.do_client_connect(connect_packet, gen_connack(2000000, 20), port=port)
        sock.close()


def test_global_max_clients():
    connect1_packet = mqtt_packets.gen_connect("reload-max-1", proto_ver=5)
    connect2_packet = mqtt_packets.gen_connect("reload-max-2", proto_ver=5)
    connack_ok = mqtt_packets.gen_connack(rc=0, proto_ver=5)
    connack_busy = mqtt_packets.gen_connack(rc=mqtt5_rc.SERVER_BUSY, proto_ver=5, property_helper=False)

    port = mosq_test.get_port()
    broker = MosquittoBroker(config=BrokerConfig(listeners=[ListenerConfig(port=port)], allow_anonymous=True,
        global_max_clients=1))
    with broker:
        sock1 = mosq_test.do_client_connect(connect1_packet, connack_ok, port=port)
        sock2 = mosq_test.do_client_connect(connect2_packet, connack_busy, port=port)
        sock2.close()

        reload_config(broker, port, global_max_clients=2)
        sock2 = mosq_test.do_client_connect(connect2_packet, connack_ok, port=port)
        sock2.close()
        sock1.close()


def test_max_queued_messages():
    connect_sub = mqtt_packets.gen_connect("reload-queue-sub", clean_session=False)
    connack_new = mqtt_packets.gen_connack(rc=0)
    connack_resumed = mqtt_packets.gen_connack(flags=1, rc=0)
    subscribe_packet = mqtt_packets.gen_subscribe(1, "reload/queue", 1)
    suback_packet = mqtt_packets.gen_suback(1, 1)
    connect_pub = mqtt_packets.gen_connect("reload-queue-pub")

    port = mosq_test.get_port()
    broker = MosquittoBroker(config=BrokerConfig(listeners=[ListenerConfig(port=port)], allow_anonymous=True,
        max_queued_messages=1, max_inflight_messages=1))
    with broker:
        sub = mosq_test.do_client_connect(connect_sub, connack_new, port=port)
        mosq_test.do_send_receive(sub, subscribe_packet, suback_packet, "suback")
        sub.close()

        reload_config(broker, port, max_queued_messages=10, max_inflight_messages=1)
        pub = mosq_test.do_client_connect(connect_pub, connack_new, port=port)
        for i in range(1, 6):
            mosq_test.do_send_receive(pub, mqtt_packets.gen_publish("reload/queue", qos=1, mid=i, payload=f"msg{i}"),
                mqtt_packets.gen_puback(i), "puback")
        pub.close()

        sub = mosq_test.do_client_connect(connect_sub, connack_resumed, port=port)
        for i in range(1, 6):
            mosq_test.expect_packet(sub, f"publish {i}", mqtt_packets.gen_publish("reload/queue", qos=1, mid=i, payload=f"msg{i}"))
            sub.send(mqtt_packets.gen_puback(i))
        sub.close()


def test_reduce_max_keepalive():
    # A client that is already connected must keep its own keepalive when
    # max_keepalive is reduced to less than that.
    connect_packet = mqtt_packets.gen_connect("reload-keepalive", keepalive=60)
    connack_packet = mqtt_packets.gen_connack(rc=0)

    port = mosq_test.get_port()
    broker = MosquittoBroker(config=BrokerConfig(listeners=[ListenerConfig(port=port)], allow_anonymous=True,
        max_keepalive=100))
    with broker:
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        reload_config(broker, port, max_keepalive=1)
        time.sleep(4)
        mosq_test.do_ping(sock)
        sock.close()


test_connack_values()
test_global_max_clients()
test_max_queued_messages()
test_reduce_max_keepalive()
