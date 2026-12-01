#!/usr/bin/env python3

# Experimental MQTT 5 priority: negotiate opt-in and reorder only eligible
# queued messages. Use Receive Maximum=1 to create a deterministic backlog.

from mosq_test_helper import *
from tempfile import TemporaryDirectory

CAPABILITY = mqtt5_props.gen_string_pair_prop(
    mqtt5_props.USER_PROPERTY, "x-mqtt-message-priority", "1")


def priority(value):
    return mqtt5_props.gen_string_pair_prop(
        mqtt5_props.USER_PROPERTY, "x-mqtt-priority", value)


# (topic, payload, properties). The first message is held in flight.
MESSAGES = [
    ("priority/a", "inflight", priority("0")),
    ("priority/a", "low", priority("1")),
    ("priority/a", "first-high", priority("255")),
    ("priority/a", "second-high", priority("255")),
    ("priority/a", "missing", b""),
    ("priority/a", "invalid", priority("256")),
    ("priority/a", "duplicate", priority("255") + priority("1")),
    ("priority/a", "empty", priority("")),
    ("priority/a", "ordinary-property", mqtt5_props.gen_string_pair_prop(
        mqtt5_props.USER_PROPERTY, "", "value")),
    ("ordered/a", "barrier", priority("255")),
    ("priority/b", "after-barrier-low", priority("2")),
    ("priority/b", "after-barrier-high", priority("100")),
]
FIFO = list(range(len(MESSAGES)))
PRIORITY_ORDER = [0, 2, 3, 1, 4, 5, 6, 7, 8, 9, 11, 10]


def connect_subscriber(port, request, accepted, proto_ver=5, persistent=False,
                       resumed=False, window=1):
    props = mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, window) + request
    packet = mqtt_packets.gen_connect("priority-sub", proto_ver=proto_ver,
                                      properties=props, clean_session=not persistent,
                                      session_expiry=3600 if persistent else -1)
    connack = mqtt_packets.gen_connack(flags=int(resumed), rc=0, proto_ver=proto_ver,
                                       properties=CAPABILITY if accepted else b"")
    sock = mosq_test.do_client_connect(packet, connack, port=port, timeout=5)
    if not resumed:
        mosq_test.do_send_receive(
            sock, mqtt_packets.gen_subscribe(1, "#", 2, proto_ver=proto_ver),
            mqtt_packets.gen_suback(1, 2, proto_ver=proto_ver), "suback")
    return sock


def publish(sock, index, qos, extra_properties=b""):
    topic, payload, props = MESSAGES[index]
    props += extra_properties
    mid = index + 100
    packet = mqtt_packets.gen_publish(topic, qos=qos, mid=mid, payload=payload,
                                      proto_ver=5, properties=props)
    if qos == 1:
        mosq_test.do_send_receive(sock, packet, mqtt_packets.gen_puback(mid, proto_ver=5), "publisher puback")
    else:
        mosq_test.do_send_receive(sock, packet, mqtt_packets.gen_pubrec(mid, proto_ver=5), "publisher pubrec")
        mosq_test.do_send_receive(sock, mqtt_packets.gen_pubrel(mid, proto_ver=5),
                                 mqtt_packets.gen_pubcomp(mid, proto_ver=5), "publisher pubcomp")


def expect_message(sock, index, qos, proto_ver=5, dup=False):
    topic, payload, props = MESSAGES[index]
    mid = index + 1
    packet = mqtt_packets.gen_publish(topic, qos=qos, mid=mid, payload=payload, dup=dup,
                                      proto_ver=proto_ver, properties=props)
    mosq_test.expect_packet(sock, payload, packet)


def acknowledge(sock, index, qos, proto_ver=5):
    mid = index + 1
    if qos == 1:
        sock.sendall(mqtt_packets.gen_puback(mid, proto_ver=proto_ver))
    else:
        mosq_test.do_send_receive(sock, mqtt_packets.gen_pubrec(mid, proto_ver=proto_ver),
                                 mqtt_packets.gen_pubrel(mid, proto_ver=proto_ver), "subscriber pubrel")
        sock.sendall(mqtt_packets.gen_pubcomp(mid, proto_ver=proto_ver))


def do_test(enabled, request, accepted, order, qos=1, proto_ver=5):
    port = mosq_test.get_port()
    # The server-side limit also exercises MQTT 3.1.1 (no Receive Maximum).
    config = "allow_anonymous true\nmax_inflight_messages 1\n"
    if enabled:
        config += "message_priority_topic priority/#\n"
    alias_props = mqtt5_props.gen_uint16_prop(mqtt5_props.TOPIC_ALIAS_MAXIMUM, 10)
    limit_props = mqtt5_props.gen_uint32_prop(mqtt5_props.MAXIMUM_PACKET_SIZE, 2000000) \
        + mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, 1)
    connack_props = alias_props + limit_props
    with MosquittoBroker(port=port, config=config):
        props = mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, 1) + request
        connect = mqtt_packets.gen_connect("priority-sub", proto_ver=proto_ver, properties=props)
        sub_props = alias_props + (CAPABILITY if accepted else b"") + limit_props
        connack = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver,
                                          properties=sub_props, property_helper=False)
        with mosq_test.do_client_connect(connect, connack, port=port, timeout=5) as sub:
            mosq_test.do_send_receive(sub, mqtt_packets.gen_subscribe(1, "#", 2, proto_ver=proto_ver),
                                     mqtt_packets.gen_suback(1, 2, proto_ver=proto_ver), "suback")
            connect = mqtt_packets.gen_connect("priority-pub", proto_ver=5)
            connack = mqtt_packets.gen_connack(rc=0, proto_ver=5, properties=connack_props, property_helper=False)
            with mosq_test.do_client_connect(connect, connack, port=port, timeout=5) as pub:
                publish(pub, 0, qos)
                expect_message(sub, 0, qos, proto_ver)
                for index in FIFO[1:]:
                    publish(pub, index, qos)
                acknowledge(sub, 0, qos, proto_ver)
                for index in order[1:]:
                    expect_message(sub, index, qos, proto_ver)
                    acknowledge(sub, index, qos, proto_ver)


def do_reconnect_test(opt_in, restart=False):
    port = mosq_test.get_port()
    with TemporaryDirectory() as directory:
        config = "allow_anonymous true\nmessage_priority_topic priority/#\n"
        if restart:
            config += f"persistence true\npersistence_location {directory}/\n"
        with MosquittoBroker(port=port, config=config, remove_files=False,
                             config_file_name=f"{directory}/broker.conf") as broker:
            with connect_subscriber(port, CAPABILITY, True, persistent=True) as sub:
                sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
                assert sub.recv(1) == b""
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                for index in FIFO:
                    publish(pub, index, 1)
            if restart:
                broker.stop()
                broker.start()
            # With no messages in flight, index 0 is also eligible for reordering.
            order = [2, 3, 1, 0, 4, 5, 6, 7, 8, 9, 11, 10] if opt_in else FIFO
            request = CAPABILITY if opt_in else b""
            with connect_subscriber(port, request, opt_in, persistent=True, resumed=True) as sub:
                for index in order:
                    expect_message(sub, index, 1)
                    acknowledge(sub, index, 1)


def do_append_test(initial_count):
    # Append while an index already exists, both with and without a barrier.
    port = mosq_test.get_port()
    config = "allow_anonymous true\nmessage_priority_topic priority/#\n"
    with MosquittoBroker(port=port, config=config):
        with connect_subscriber(port, CAPABILITY, True) as sub:
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                publish(pub, 0, 1)
                expect_message(sub, 0, 1)
                for index in FIFO[1:initial_count]:
                    publish(pub, index, 1)
                acknowledge(sub, 0, 1)
                expect_message(sub, 2, 1)
                for index in FIFO[initial_count:]:
                    publish(pub, index, 1)
                acknowledge(sub, 2, 1)
                for index in PRIORITY_ORDER[2:]:
                    expect_message(sub, index, 1)
                    acknowledge(sub, index, 1)


def do_index_reconnect_test(opt_in):
    # Reconnect with a partially drained index and an unacknowledged message.
    port = mosq_test.get_port()
    config = "allow_anonymous true\nmessage_priority_topic priority/#\n"
    with MosquittoBroker(port=port, config=config):
        with connect_subscriber(port, CAPABILITY, True, persistent=True) as sub:
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                publish(pub, 0, 1)
                expect_message(sub, 0, 1)
                for index in FIFO[1:]:
                    publish(pub, index, 1)
            acknowledge(sub, 0, 1)
            expect_message(sub, 2, 1)
            sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
            assert sub.recv(1) == b""
        request = CAPABILITY if opt_in else b""
        with connect_subscriber(port, request, opt_in, persistent=True, resumed=True) as sub:
            expect_message(sub, 2, 1, dup=True)
            acknowledge(sub, 2, 1)
            order = PRIORITY_ORDER[2:] if opt_in else [i for i in FIFO if i not in (0, 2)]
            for index in order:
                expect_message(sub, index, 1)
                acknowledge(sub, index, 1)


def do_index_clean_start_test():
    # Discard a session that still has an index and queued messages.
    port = mosq_test.get_port()
    config = "allow_anonymous true\nmessage_priority_topic priority/#\n"
    with MosquittoBroker(port=port, config=config):
        with connect_subscriber(port, CAPABILITY, True, persistent=True) as sub:
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                publish(pub, 0, 1)
                expect_message(sub, 0, 1)
                for index in FIFO[1:]:
                    publish(pub, index, 1)
            acknowledge(sub, 0, 1)
            expect_message(sub, 2, 1)
            sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
            assert sub.recv(1) == b""
        with connect_subscriber(port, b"", False) as sub:
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                publish(pub, 0, 1)
                expect_message(sub, 0, 1)
                acknowledge(sub, 0, 1)


def do_expired_barrier_test():
    # Reconnect promotes a message, then the expiry sweep removes the indexed
    # prefix's barrier. The next selection must include the newly eligible tail.
    port = mosq_test.get_port()
    config = "allow_anonymous true\nmessage_priority_topic priority/#\n"
    with MosquittoBroker(port=port, config=config):
        with connect_subscriber(port, CAPABILITY, True, persistent=True) as sub:
            sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
            assert sub.recv(1) == b""
        with mosq_test.pub_helper(port, proto_ver=5) as pub:
            for index in FIFO:
                expiry = mqtt5_props.gen_uint32_prop(mqtt5_props.MESSAGE_EXPIRY_INTERVAL, 1) if index == 9 else b""
                publish(pub, index, 1, extra_properties=expiry)
        time.sleep(3)
        with connect_subscriber(port, CAPABILITY, True, persistent=True, resumed=True) as sub:
            for index in [2, 3, 11, 10, 1, 0, 4, 5, 6, 7, 8]:
                expect_message(sub, index, 1)
                acknowledge(sub, index, 1)


def do_mid_wrap_test(qos, opt_out=False, window=2, restart=False,
                     port=None, persistence_plugin=None):
    # The first and 65536th queued messages have the same outgoing MID.
    # Leave one slot free while the MID is still in use. A large window
    # exercises the bitmap lookup, not just the linear fallback.
    port = mosq_test.get_port() if port is None else port
    count = 65536
    config = ("allow_anonymous true\nmessage_priority_topic priority/#\n"
              "max_queued_messages 65540\nset_tcp_nodelay true\n")
    topic = "priority/wrap"
    high = priority("255")
    low = priority("0")
    first_props = low if opt_out else high
    filler_props = priority("254") if opt_out else high

    def packet(index, mid, packet_qos, props, dup=False):
        return mqtt_packets.gen_publish(topic, packet_qos, mid=mid,
                                        payload=str(index), proto_ver=5,
                                        properties=props, dup=dup)

    with TemporaryDirectory() as directory:
        if persistence_plugin is not None:
            config += (f"plugin {persistence_plugin}\n"
                       f"plugin_opt_db_file {directory}/mosquitto.sqlite3\n")
        elif restart:
            config += f"persistence true\npersistence_location {directory}/\n"
        with MosquittoBroker(port=port, config=config, remove_files=False,
                             config_file_name=f"{directory}/broker.conf") as broker:
            with connect_subscriber(port, CAPABILITY, True, persistent=True, window=window) as sub:
                sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
                assert sub.recv(1) == b""
            with mosq_test.pub_helper(port, proto_ver=5) as pub:
                def publish_endpoint(index, props):
                    pub.sendall(packet(index, 1, qos, props))
                    if qos == 2:
                        mosq_test.expect_packet(pub, "publisher pubrec", mqtt_packets.gen_pubrec(1, proto_ver=5))
                        mosq_test.do_send_receive(pub, mqtt_packets.gen_pubrel(1, proto_ver=5),
                                                 mqtt_packets.gen_pubcomp(1, proto_ver=5), "publisher pubcomp")
                    else:
                        mosq_test.expect_packet(pub, "publisher puback", mqtt_packets.gen_puback(1, proto_ver=5))

                # Only the endpoints need QoS 2. Batch QoS 1 fillers within the
                # publisher's quota to advance the broker's packet ID counter.
                publish_endpoint(0, first_props)
                for start in range(1, count-1, 20):
                    end = min(start+20, count-1)
                    pub.sendall(b"".join(packet(i, i+1, 1, filler_props if i < window-1 else low) for i in range(start, end)))
                    for i in range(start, end):
                        mosq_test.expect_packet(pub, "filler puback", mqtt_packets.gen_puback(i+1, proto_ver=5))
                publish_endpoint(count-1, high)
                first = count-1 if opt_out else 0
                second = 0 if opt_out else count-1
                second_props = first_props if opt_out else high

                def check_release(sub, pub):
                    # A live arrival must not bypass the blocked queued message.
                    mosq_test.do_send_receive(pub, packet(count, 2, 1, low),
                                             mqtt_packets.gen_puback(2, proto_ver=5), "live puback")
                    mosq_test.do_ping(sub, "no bypass while identifier is in use")
                    if qos == 2:
                        mosq_test.do_send_receive(sub, mqtt_packets.gen_pubrec(1, proto_ver=5),
                                                 mqtt_packets.gen_pubrel(1, proto_ver=5), "subscriber pubrel")
                        mosq_test.do_ping(sub, "no colliding PUBLISH before PUBCOMP")
                        sub.sendall(mqtt_packets.gen_pubcomp(1, proto_ver=5))
                    else:
                        sub.sendall(mqtt_packets.gen_puback(1, proto_ver=5))
                    mosq_test.expect_packet(sub, "second PUBLISH", packet(second, 1, qos, second_props))
                    mosq_test.expect_packet(sub, "first filler", packet(window-1, window, 1, low))

                with connect_subscriber(port, CAPABILITY, True, persistent=True,
                                        resumed=True, window=window) as sub:
                    mosq_test.expect_packet(sub, "first PUBLISH", packet(first, 1, qos, high))
                    for i in range(1, window-1):
                        mosq_test.expect_packet(sub, "high filler", packet(i, i+1, 1, filler_props))
                    mosq_test.do_ping(sub, "no colliding PUBLISH before acknowledgement")
                    if opt_out:
                        sub.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
                        assert sub.recv(1) == b""
                    else:
                        check_release(sub, pub)
            if opt_out:
                if restart:
                    broker.stop()
                    # No policy or opt-in after restart: the on-disk backlog
                    # still contains a previously reordered in-flight MID.
                    with open(f"{directory}/broker.conf", "r") as config_file:
                        restored_config = config_file.read().replace("message_priority_topic priority/#\n", "")
                    with open(f"{directory}/broker.conf", "w") as config_file:
                        config_file.write(restored_config)
                    broker.start()
                with mosq_test.pub_helper(port, proto_ver=5) as pub:
                    with connect_subscriber(port, b"", False, persistent=True,
                                            resumed=True, window=window) as sub:
                        mosq_test.expect_packet(sub, "retransmission", packet(first, 1, qos, high, dup=True))
                        for i in range(1, window-1):
                            mosq_test.expect_packet(sub, "filler retransmission",
                                                    packet(i, i+1, 1, filler_props, dup=True))
                        mosq_test.do_ping(sub, "no collision after reconnect without opt-in")
                        check_release(sub, pub)


if __name__ == "__main__":
    do_test(True, CAPABILITY, True, PRIORITY_ORDER)
    do_test(True, CAPABILITY, True, PRIORITY_ORDER, qos=2)
    do_test(True, b"", False, FIFO)
    do_test(False, CAPABILITY, False, FIFO)
    do_test(True, CAPABILITY + CAPABILITY, False, FIFO)
    do_test(True, mqtt5_props.gen_string_pair_prop(mqtt5_props.USER_PROPERTY,
            "x-mqtt-message-priority", ""), False, FIFO)
    do_test(True, b"", False, FIFO, proto_ver=4)
    do_reconnect_test(False)
    do_reconnect_test(True)
    do_append_test(3)
    do_append_test(11)
    do_index_reconnect_test(False)
    do_index_reconnect_test(True)
    do_index_clean_start_test()
    do_expired_barrier_test()
    do_mid_wrap_test(1)
    do_mid_wrap_test(2)
    do_mid_wrap_test(1, opt_out=True)
    do_mid_wrap_test(1, window=64)
    do_mid_wrap_test(2, window=64)
    do_mid_wrap_test(1, opt_out=True, window=64)
    if mosq_test.check_features(["WITH_PERSISTENCE"]):
        do_reconnect_test(True, restart=True)
        do_mid_wrap_test(1, opt_out=True, restart=True)
